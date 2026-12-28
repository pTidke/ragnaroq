"""The settings of a folder: the `[index]` table of its `ragnaroq.toml`, what the manifest keeps of a run's
settings, and what a run says when they are not those of the last one. And the patterns of `ragnaroq.toml` that
match no file."""

import json
import sys
import unicodedata
from dataclasses import fields, replace

import pytest

if sys.platform == "win32":
    pytest.skip("ragnaroq index works on Linux and macOS only", allow_module_level=True)

from conftest import FakeNamer, reply
from folder_parts import inside, patch_inside
from test_folder import an_interrupt_after_installing, run, small
from test_folder_retry import Late, a_root, register

from ragnaroq import cli, folder, status
from ragnaroq.cli import main
from ragnaroq.config import Config, NamesSettings, Policy, ThirdReaderSettings
from ragnaroq.folder import OTHER_SETTINGS, RECUT, REJUDGED, STATE, FolderError, Manifest
from ragnaroq.serve.embed import CANDIDATES, DEFAULT

TRUSTED = Config(policy=Policy(accept_native_without_crosscheck=True))
AGREEMENT = (
    "Services Agreement\n\nThis Agreement is made between Acme Limited and Gamma Limited.\n\n"
    "IN WITNESS WHEREOF the parties have signed this Agreement.\n"
)
OTHER_MODEL = next(name for name in sorted(CANDIDATES) if name != DEFAULT)


def table(root, text):
    (root / "ragnaroq.toml").write_text(text, encoding="utf8")


def manifest(root):
    return json.loads((root / STATE / "manifest.json").read_text(encoding="utf8"))


@pytest.fixture
def root(tmp_path):
    """One Markdown file, and one PDF of a page with a text layer."""
    return a_root(tmp_path, register_pdf=register(1))


# ---------------------------------------------------------------- [index]: the command's options in the folder


@pytest.fixture
def made_of(root, monkeypatch):
    """What `ragnaroq index` makes of its options, asked just before it would read: `made_of(options)`."""

    class Model:
        def __init__(self, model_dir=None, download=False, pin=None):
            self.pin = pin

        def check(self):
            pass

        def version(self):
            return "1"

    monkeypatch.setattr("ragnaroq.semantic.namer.LocalNamer", Model)
    monkeypatch.setattr(cli, "LocalEmbedder", Model)
    monkeypatch.setattr(cli, "available", lambda languages, **options: [Late()])
    seen = {}

    def stop(folder_, config, *, engines, namer, **options):
        seen.update(config=config, ocr=len(engines), semantic=namer is not None)
        raise FolderError("seen")

    monkeypatch.setattr(folder, "index", stop)

    real = cli._index

    def index(args, *given, embedder=None, **named):
        seen["embed"] = None if given[-1] is None else given[-1].pin
        return real(args, *given, embedder=embedder, **named) if embedder else real(args, *given, **named)

    monkeypatch.setattr(cli, "_index", index)

    def made(*options):
        seen.clear()
        assert main(["index", str(root), *options]) == 1
        config = seen["config"]
        return {
            "lang": "+".join(config.languages),
            "dpi": config.dpi,
            "ocr": "auto" if seen["ocr"] else "none",
            "trust-native": config.policy.accept_native_without_crosscheck,
            "semantic": seen["semantic"],
            "embed": seen["embed"] is not None,
            "embed-model": seen["embed"],
            "chunk-chars": config.chunk_chars,
            "jobs": config.jobs,
            "exclude": list(config.exclude),
        }

    return made


PLAIN = {
    "lang": "eng",
    "dpi": 200,
    "ocr": "auto",
    "trust-native": False,
    "semantic": False,
    "embed": False,
    "embed-model": None,
    "chunk-chars": 1200,
    "jobs": 0,
    "exclude": [],
}
# Each key: what the table says, what that makes of the options, and the option that says otherwise.
KEYS = {
    "lang": ('lang = "eng+hin"', {"lang": "eng+hin"}, ["--lang", "deu"], {"lang": "deu"}),
    "dpi": ("dpi = 300", {"dpi": 300}, ["--dpi", "200"], {}),
    "ocr": ('ocr = "none"', {"ocr": "none"}, ["--ocr", "auto"], {}),
    "trust-native": ("trust-native = true", {"trust-native": True}, ["--no-trust-native"], {}),
    "semantic": ("semantic = true", {"semantic": True}, ["--no-semantic"], {}),
    "embed": ("embed = true", {"embed": True, "embed-model": DEFAULT}, ["--no-embed"], {}),
    "embed-model": (
        f'embed = true\nembed-model = "{OTHER_MODEL}"',
        {"embed": True, "embed-model": OTHER_MODEL},
        ["--embed-model", DEFAULT],
        {"embed": True, "embed-model": DEFAULT},
    ),
    "chunk-chars": ("chunk-chars = 800", {"chunk-chars": 800}, ["--chunk-chars", "1200"], {}),
    "jobs": ("jobs = 2", {"jobs": 2}, ["--jobs", "1"], {"jobs": 1}),
    "exclude": (  # the one that adds: to leave out less, a person edits the file
        'exclude = ["drafts/"]',
        {"exclude": ["drafts/"]},
        ["--exclude", "*.tmp"],
        {"exclude": ["drafts/", "*.tmp"]},
    ),
}


def test_every_key_of_the_table_is_tested():
    from ragnaroq.semantic.overrides import INDEX_KEYS

    assert tuple(KEYS) == tuple(INDEX_KEYS)


@pytest.mark.parametrize("key", KEYS)
def test_a_key_of_the_index_table_is_that_option_and_the_command_line_wins(root, made_of, key):
    text, with_table, option, with_both = KEYS[key]
    assert made_of() == PLAIN
    table(root, f"[index]\n{text}\n")
    assert made_of() == {**PLAIN, **with_table}
    assert made_of(*option) == {**PLAIN, **with_both}


def test_an_option_that_the_table_does_not_hold_is_as_the_command_has_it(root, made_of):
    table(root, "[index]\ndpi = 300\n")
    assert made_of("--lang", "hin", "--trust-native") == {
        **PLAIN,
        "dpi": 300,
        "lang": "hin",
        "trust-native": True,
    }


def test_the_table_is_applied_by_a_real_run_and_by_a_dry_run(root, capsys):
    text = "The words of the note go on, one after another, and are cut where a sentence ends. " * 24
    small(root, **{"note.md": f"# A note\n\n{text}\n"})
    table(root, '[index]\nchunk-chars = 300\nocr = "none"\n')
    main(["index", str(root)])
    chunks = (root / STATE / "chunks.jsonl").read_text(encoding="utf8").splitlines()
    assert len(chunks) > 4 and manifest(root)["settings"]["chunk-chars"] == 300
    capsys.readouterr()
    assert main(["index", str(root), "--dry-run"]) == 0
    assert json.loads(capsys.readouterr().out)["dry_run"]["reused"] == 2


def test_the_length_that_min_chars_is_held_to_is_the_one_of_the_run(root, capsys):
    text = '[index]\nchunk-chars = 3000\n[chunking]\n"*.md" = { strategy = "sentences", min_chars = 1400 }\n'
    table(root, text)
    assert main(["index", str(root), "--ocr", "none"]) in (0, 2)
    capsys.readouterr()
    assert main(["index", str(root), "--ocr", "none", "--chunk-chars", "1200"]) == 1
    assert "line 4: min_chars = 1400 is outside 0 to 600" in capsys.readouterr().err


def test_a_mistake_in_the_table_stops_the_command_before_a_model_is_looked_for(root, capsys, monkeypatch):
    def never(*args, **options):
        pytest.fail("the settings are read first")

    monkeypatch.setattr("ragnaroq.semantic.namer.LocalNamer", never)
    monkeypatch.setattr(cli, "available", never)
    table(root, "[index]\ndpi = 300\ntrust_native = true\n")
    assert main(["index", str(root), "--semantic"]) == 1
    printed = capsys.readouterr()
    assert printed.out == "" and not (root / STATE).exists()
    assert json.loads(printed.err)["error"].startswith(
        "ragnaroq.toml: line 3: unknown key 'trust_native' (did you mean trust-native?)"
    )


def test_from_python_the_table_is_checked_and_the_arguments_count(root):
    table(root, "[index]\nchunk-chars = 300\n")
    run(root)
    assert manifest(root)["settings"]["chunk-chars"] == 1200
    table(root, "[index]\nchunk-chars = 30\n")
    with pytest.raises(FolderError, match="line 2: chunk-chars = 30 is outside 200 to 4000"):
        run(root)


# ---------------------------------------------------------------- the settings in the manifest


def test_the_manifest_records_the_settings_under_the_names_of_the_options(root):
    config = Config(languages=("eng", "hin"), dpi=300, chunk_chars=800, exclude_scripts=("Deva",))
    run(root, replace(config, drop_furniture=False, policy=Policy(same_letters=True)), engines=[Late()])
    kept = manifest(root)["settings"]
    assert {key: kept[key] for key in ("lang", "dpi", "chunk-chars", "exclude-script", "ocr")} == {
        "lang": "eng+hin",
        "dpi": 300,
        "chunk-chars": 800,
        "exclude-script": ["Deva"],
        "ocr": ["bars 1"],
    }
    assert kept["keep-furniture"] is True and kept["same-letters"] is True
    assert kept["trust-native"] is False and kept["semantic"] == "" and kept["third-reader"] == ""
    assert kept["max_pages"] == 1000  # only Python can set it


def test_the_models_that_ran_are_recorded_with_their_version(root):
    run(root, namer=FakeNamer(reply()), third_reader=Late(), describer=Late())
    kept = manifest(root)["settings"]
    assert (kept["semantic"], kept["third-reader"], kept["describe-images"]) == (
        "fake fake 1",
        "bars 1",
        "bars 1",
    )
    assert kept["semantic-seconds"] == 31 and kept["third-reader-budget"] is None


def test_every_setting_is_recorded_or_said_to_change_nothing():
    """One that nobody placed is recorded all the same, by the name of its field."""
    everything = {field.name for kind in (Config, Policy) for field in fields(kind)}
    everything |= {f"names.{field.name}" for field in fields(NamesSettings)}
    everything |= {f"third_reader.{field.name}" for field in fields(ThirdReaderSettings)}
    left_out = {"jobs", "isolate_pages", "version", "policy", "names", "third_reader"}
    recorded = inside._recorded(Config(), inside._settings(Config(), [], Late()), ["fake", "1"])
    named = {inside._OPTIONS.get(name, name) for name in everything - left_out}
    assert set(recorded) == named | {"ocr", "third-reader", "describe-images", "semantic"}


def test_jobs_are_not_recorded(root):
    run(root, Config(jobs=1))
    one = (root / STATE / "manifest.json").read_bytes()
    run(root, Config(jobs=2))
    assert (root / STATE / "manifest.json").read_bytes() == one


# ---------------------------------------------------------------- a setting that is not the last run's


def test_a_changed_setting_is_named_before_any_file_is_read(root, capsys):
    main(["index", str(root), "--ocr", "none", "--trust-native"])
    capsys.readouterr()
    main(["index", str(root), "--ocr", "none"])
    lines = capsys.readouterr().err.splitlines()
    assert lines[0] == "--trust-native was on in the last run and is off now: 1 file is judged again for it."
    assert [line.split()[1] for line in lines[1:3]] == ["note.md", "register.pdf"]
    main(["index", str(root), "--ocr", "none", "--quiet"])  # nothing changed, so nothing is said
    assert capsys.readouterr().err == ""


def test_dry_run_names_the_changed_setting(root, capsys):
    main(["index", str(root), "--ocr", "none", "--trust-native"])
    capsys.readouterr()
    assert main(["index", str(root), "--ocr", "none", "--dry-run"]) == 0
    lines = capsys.readouterr().err.splitlines()
    assert lines[:2] == [
        "--trust-native was on in the last run and is off now: 1 file is judged again for it.",
        f"judged   register.pdf ({REJUDGED})",
    ]


CHANGES = [
    ({"languages": ("hin",)}, "--lang was eng in the last run and is hin now", 2),
    ({"dpi": 300}, "--dpi was 200 in the last run and is 300 now", 1),
    ({"exclude_scripts": ("Deva",)}, "--exclude-script was none in the last run and is Deva now", 3),
    ({"drop_furniture": False}, "--keep-furniture was off in the last run and is on now", 1),
    ({"max_cells": 100}, "--max-cells was 200,000 in the last run and is 100 now", 2),
    ({"page_timeout_seconds": 90.0}, "--page-timeout was 60 in the last run and is 90 now", 1),
    ({"max_pages": 10}, "max_pages was 1,000 in the last run and is 10 now", 1),
    ({"file_timeout_seconds": 90.0}, "--file-timeout was 120 in the last run and is 90 now", 0),
]


@pytest.mark.parametrize(("change", "said", "files"), CHANGES, ids=[next(iter(c)) for c, _, _ in CHANGES])
def test_the_line_says_how_many_files_it_makes_the_run_read_again(root, change, said, files):
    small(root, **{"rates.csv": "a,b\n1,2\n"})
    run(root)
    told = []
    config = replace(Config(), **change)
    planned = folder.plan(root, config, engines=[])
    report = run(root, config, notice=told.append)
    count = {0: "no file is", 1: "1 file is"}.get(files, f"{files} files are")
    assert told == [f"{said}: {count} read again for it."]
    assert planned.changed_settings == report.changed_settings == told
    assert sum(step.why == OTHER_SETTINGS for step in report.steps) == files


def test_a_longer_chunk_cuts_every_file_again(root):
    run(root)
    report = run(root, Config(chunk_chars=800))
    assert report.changed_settings == [
        "--chunk-chars was 1,200 in the last run and is 800 now: 2 files are cut again for it."
    ]
    assert sum(step.why == RECUT for step in report.steps) == 2


def test_each_changed_setting_has_its_line(root):
    run(root, TRUSTED)
    report = run(root, Config(chunk_chars=800))
    assert report.changed_settings == [
        "--chunk-chars was 1,200 in the last run and is 800 now: 1 file is cut again for it.",
        "--trust-native was on in the last run and is off now: 1 file is judged again for it.",
    ]
    assert [step.action for step in report.steps] == ["cut", "judged"]


def test_a_file_that_is_read_or_has_failed_is_not_judged_for_a_setting(root):
    small(root, **{"broken.pdf": "%PDF-1.4 and no more"})
    assert run(root).failed == 1
    said = "--trust-native was off in the last run and is on now"
    (line,) = folder.plan(root, TRUSTED, engines=[]).changed_settings
    assert line == f"{said}: 1 file is judged again for it."
    larger = folder.plan(root, replace(TRUSTED, dpi=300), engines=[])
    assert larger.changed_settings == [
        "--dpi was 200 in the last run and is 300 now: 2 files are read again for it.",
        f"{said}: no file is judged again for it.",
    ]


def test_ocr_that_is_gone_or_another_is_named(root):
    run(root, engines=[Late()])
    assert folder.plan(root, Config(), engines=[]).changed_settings == [
        "OCR was by bars 1 in the last run and is off now: 2 files are read again for it."
    ]
    newer = Late()
    newer.version = lambda: "2"
    assert folder.plan(root, Config(), engines=[newer]).changed_settings == [
        "OCR was by bars 1 in the last run and is by bars 2 now: 2 files are read again for it."
    ]


def test_a_rule_for_ocr_judges_nothing_again_where_there_is_no_ocr(root):
    run(root)
    strict = Config(policy=Policy(same_letters=True))
    (line,) = folder.plan(root, strict, engines=[]).changed_settings
    assert line == "--same-letters was off in the last run and is on now: no file is judged again for it."
    run(root, engines=[Late()])
    (line,) = folder.plan(root, strict, engines=[Late()]).changed_settings
    assert line == "--same-letters was off in the last run and is on now: 2 files are judged again for it."


def test_more_time_reads_again_the_files_that_had_run_out_of_it(root):
    run(root, engines=[Late(1)])
    (line,) = folder.plan(root, Config(ocr_timeout_seconds=600), engines=[Late(1)]).changed_settings
    assert line == "--ocr-timeout was 120 in the last run and is 600 now: 1 file is read again for it."


def test_a_limit_without_an_end_is_the_same_limit_in_the_next_run(root):
    """JSON has no infinity: kept as null, it would be another value each time."""
    endless = Config(page_timeout_seconds=float("inf"))
    run(root, endless)
    assert run(root, endless).changed_settings == []
    (line,) = folder.plan(root, Config(), engines=[]).changed_settings
    assert line == "--page-timeout was inf in the last run and is 60 now: 1 file is read again for it."


@pytest.mark.parametrize(
    ("change", "done", "left"),
    [
        ({"max_bytes": 10**6}, "max_bytes was 104,857,600", "1 file is read again for it."),
        ({"chunk_chars": 800}, "--chunk-chars was 1,200", "1 file is cut again for it."),
    ],
    ids=["read", "cut"],
)
def test_what_a_run_did_before_it_was_killed_is_not_counted(root, monkeypatch, change, done, left):
    run(root)
    config = replace(Config(jobs=1), **change)
    real = an_interrupt_after_installing(monkeypatch, {"note.md"})
    with pytest.raises(KeyboardInterrupt):
        run(root, config)
    patch_inside(monkeypatch, "_install", real)
    report = run(root, config)
    assert [step.action for step in report.steps].count("reused") == 1
    (line,) = report.changed_settings
    assert line.startswith(done) and line.endswith(left)


def test_what_a_run_judged_before_it_was_killed_is_not_counted(root, monkeypatch):
    (root / "second.pdf").write_bytes((root / "register.pdf").read_bytes() + b"% another\n")
    run(root)
    real = an_interrupt_after_installing(monkeypatch, {"register.pdf"})
    with pytest.raises(KeyboardInterrupt):
        run(root, replace(TRUSTED, jobs=1))
    patch_inside(monkeypatch, "_install", real)
    report = run(root, TRUSTED)
    assert [step.action for step in report.steps] == ["reused", "reused", "judged"]
    assert report.changed_settings == [
        "--trust-native was off in the last run and is on now: 1 file is judged again for it."
    ]


def test_a_file_that_is_gone_is_not_counted(root):
    run(root, TRUSTED)
    (root / "register.pdf").unlink()
    (line,) = run(root).changed_settings
    assert line.endswith("no file is judged again for it.")


def test_the_names_model_that_is_left_out_is_named_with_what_it_takes_off(root, capsys):
    small(root, **{"note.md": AGREEMENT})
    namer = FakeNamer(reply(parties=("Acme Limited", "Gamma Limited")))
    run(root, namer=namer)
    said = [
        "--semantic was on in the last run and is off now.",
        "1 file has an issuer or parties on its chunks, which a run without --semantic takes off.",
    ]
    plan = folder.plan(root, Config(), engines=[])
    assert [*plan.changed_settings, *plan.notes] == said
    main(["index", str(root), "--ocr", "none"])
    assert capsys.readouterr().err.splitlines()[:2] == said
    assert run(root, namer=namer).changed_settings == ["--semantic was off in the last run and is on now."]


def test_a_manifest_of_an_older_version_says_no_setting_changed(root):
    run(root, TRUSTED)
    old = manifest(root)
    del old["settings"]
    (root / STATE / "manifest.json").write_text(json.dumps(old), encoding="utf8")
    report = run(root)
    assert report.changed_settings == [] and [step.action for step in report.steps] == ["reused", "judged"]
    assert "settings" in manifest(root)


def test_a_setting_that_one_of_the_two_runs_does_not_know_is_not_named(root):
    run(root)
    old = manifest(root)
    del old["settings"]["dpi"]
    old["settings"]["of a later version"] = 3
    (root / STATE / "manifest.json").write_text(json.dumps(old), encoding="utf8")
    assert folder.plan(root, Config(dpi=300), engines=[]).changed_settings == []


def test_a_manifest_without_settings_is_written_as_it_was():
    assert "settings" not in json.loads(Manifest(files=[]).model_dump_json())


# ---------------------------------------------------------------- status


def test_status_shows_the_settings_of_the_last_run(root, capsys):
    main(["index", str(root), "--ocr", "none"])
    capsys.readouterr()
    assert main(["status", str(root)]) == 0
    assert "settings: the defaults; OCR off" in capsys.readouterr().out.splitlines()
    config = replace(TRUSTED, languages=("eng", "hin"), exclude_scripts=("Deva", "Taml"), max_pages=10)
    run(root, config, engines=[Late()], namer=FakeNamer(reply()))
    found = status.look(root)
    assert found.settings == manifest(root)["settings"]
    assert (
        "settings: --lang eng+hin --exclude-script Deva --exclude-script Taml --trust-native --semantic, "
        "max_pages 10; OCR by bars 1"
    ) in status.lines(found)


def test_status_of_a_folder_whose_manifest_has_no_settings(root):
    run(root)
    old = manifest(root)
    del old["settings"]
    old["ragnaroq"] = "0.7.2"
    (root / STATE / "manifest.json").write_text(json.dumps(old), encoding="utf8")
    found = status.look(root)
    assert found.settings == {} and "settings: not recorded by ragnaroq 0.7.2" in status.lines(found)


# ---------------------------------------------------------------- patterns that match no file

DEAD = {
    "a wrong case": (
        '"Notes/*.MD" = "single"',
        'line 2: "Notes/*.MD" matches no file that was read. Case counts: notes/a.md would match in another case.',
    ),
    "a missing file": ('"gone.md" = "single"', 'line 2: "gone.md" matches no file that was read.'),
    "a pattern behind another": (
        '"*.md" = "sentences"\n"notes/a.md" = "single"',
        'line 3: "notes/a.md" is never used: "*.md" in line 2 comes first for every file that it matches. '
        "Put it above that line.",
    ),
    "a folder before a file at the root": (
        '"**/note.md" = "single"',
        'line 2: "**/note.md" matches no file that was read. **/ stands for at least one folder: without '
        'one write "note.md".',
    ),
    "brackets in a name": (
        '"Supply [signed].md" = "single"',
        'line 2: "Supply [signed].md" matches no file that was read. [ ] stands for one character of those '
        'inside: for the brackets of a name write "Supply [[]signed].md".',
    ),
    "a file that is skipped": (
        '"photo.bin" = "single"',
        'line 2: "photo.bin" matches no file that was read. It matches photo.bin, which is skipped '
        "(unsupported).",
    ),
}


@pytest.fixture
def notes(tmp_path):
    root = tmp_path / "root"
    (root / "notes").mkdir(parents=True)
    for name in ("note.md", "notes/a.md", "notes/b.md", "Supply [signed].md"):
        (root / name).write_text("# A note\n\nWords.\n", encoding="utf8")
    (root / "photo.bin").write_bytes(b"\x00\x01")
    return root


@pytest.mark.parametrize("kind", DEAD)
def test_a_pattern_that_matches_no_file_gets_a_note(notes, kind):
    entry, note = DEAD[kind]
    table(notes, f"[chunking]\n{entry}\n")
    planned = folder.plan(notes, Config(), engines=[])
    assert planned.notes == [f"ragnaroq.toml {note}"] and run(notes).notes == planned.notes


def test_a_pattern_that_matches_a_file_gets_no_note(notes):
    lines = ['"notes/a.md" = "single"', '"*/*.md" = "single"', '"Supply [[]signed].md" = "single"']
    table(notes, "\n".join(["[chunking]", *lines]) + "\n")
    assert run(notes).notes == []


@pytest.mark.parametrize(("on_disk", "written"), [("NFC", "NFD"), ("NFD", "NFC")])
def test_a_name_in_another_unicode_form_is_the_same_name(tmp_path, on_disk, written):
    name = "Résumé of the café.md"
    small(tmp_path, **{unicodedata.normalize(on_disk, name): AGREEMENT})
    key = unicodedata.normalize(written, name)
    table(
        tmp_path,
        f'[chunking]\n"{key}" = "single"\n[confirm]\n"{key}" = {{ parties = ["Gamma Limited", "Nobody"] }}\n'
        f'[reject]\n"{key}" = {{ parties = ["Acme Limited"] }}\n',
    )
    report = run(tmp_path, namer=FakeNamer(reply(parties=("Acme Limited", "Gamma Limited"))))
    (entry,) = [entry for entry in report.manifest.files if entry.status != "skipped"]
    assert entry.strategy == "single"
    (chunk,) = (tmp_path / STATE / "chunks.jsonl").read_text(encoding="utf8").splitlines()
    assert json.loads(chunk)["metadata"]["parties"] == ["Gamma Limited"]
    assert len(report.notes) == 1  # and the note on the name that is not there has its line
    assert report.notes[0].startswith('ragnaroq.toml line 4: "Nobody" is ')
