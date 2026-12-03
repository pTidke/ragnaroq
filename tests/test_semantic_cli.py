"""The command line's names switches: --semantic for index and convert, its model and download switches, and
the two time limits. The real model is never loaded: tests put a stand-in behind `LocalNamer`."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import FakeNamer, reply

import ragnaroq
from ragnaroq import Config, isolation, write
from ragnaroq.cli import main
from ragnaroq.config import NamesSettings
from ragnaroq.pipeline import name_outputs
from ragnaroq.semantic.model import DocumentMetadata
from ragnaroq.semantic.stage import Cached, names_key, reader_identity

# the execution line: a document makes parties only when its parties executed it (R33 rule 1 a)
EXECUTED = "\nIN WITNESS WHEREOF the parties have signed this Agreement.\n"
CONTRACT = "Services Agreement\n\nThis Agreement is made between Acme Ltd and Beta Corp.\n" + EXECUTED


def both(text):
    return reply(parties=[n for n in ("Acme Ltd", "Beta Corp") if n in text])


class Stand:
    """What `LocalNamer` is patched to: a factory that records how it was called and hands out one
    `FakeNamer` whose `check()` does what a test says."""

    def __init__(self, answer=both, check_error: Exception | None = None):
        self.namer = FakeNamer(answer)
        self.check_error = check_error
        self.made: list[dict] = []
        self.checked = 0

    def __call__(self, model_dir=None, download=False, **kwargs):
        self.made.append({"model_dir": model_dir, "download": download, **kwargs})
        stand = self

        def check():
            stand.checked += 1
            if stand.check_error is not None:
                raise stand.check_error

        self.namer.check = check
        return self.namer


@pytest.fixture
def stand(monkeypatch):
    """Ruling R4: the CLI imports `LocalNamer` lazily from `ragnaroq.semantic.namer`, so that is the target."""
    made = Stand()
    monkeypatch.setattr("ragnaroq.semantic.namer.LocalNamer", made)
    return made


@pytest.fixture
def contract(tmp_path):
    path = tmp_path / "contract.md"
    path.write_text(CONTRACT, encoding="utf8")
    return path


def chunks_of(out: Path) -> list[dict]:
    return [json.loads(line) for line in (out / "chunks.jsonl").read_text(encoding="utf8").splitlines()]


def metadata_of(out: Path) -> DocumentMetadata:
    return DocumentMetadata.model_validate_json((out / "metadata.json").read_text(encoding="utf8"))


# --- the model's files ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("command", ["index", "convert"])
def test_index_with_missing_model_files_names_the_download_switch(command, tmp_path, contract, capsys):
    """No pinned file in --semantic-models: exit 1, and the error says which switch fetches them."""
    root = tmp_path / "docs"
    root.mkdir()
    (root / "a.md").write_text(CONTRACT, encoding="utf8")
    target = [str(root)] if command == "index" else [str(contract), "--out", str(tmp_path / "o")]
    code = main(
        [command, *target, "--ocr", "none", "--semantic", "--semantic-models", str(tmp_path / "none")]
    )
    err = capsys.readouterr().err
    assert code == 1
    assert "--semantic-download" in json.loads(err.strip().splitlines()[-1])["error"]
    assert not (tmp_path / "o").exists() and not (root / ".ragnaroq").exists()  # nothing was read or written


def test_a_namer_that_cannot_run_exits_1_with_its_reason(stand, tmp_path, contract, capsys):
    from ragnaroq.ocr import EngineUnavailable

    stand.check_error = EngineUnavailable("Install ragnaroq[semantic].")
    assert main(["convert", str(contract), "--out", str(tmp_path / "o"), "--semantic"]) == 1
    assert json.loads(capsys.readouterr().err) == {"error": "Install ragnaroq[semantic]."}
    stand.check_error = OSError("disk gone")
    assert main(["convert", str(contract), "--out", str(tmp_path / "o"), "--semantic"]) == 1
    assert json.loads(capsys.readouterr().err) == {"error": "disk gone"}
    assert not (tmp_path / "o").exists()


def test_the_model_and_download_switches_reach_the_namer(stand, tmp_path, contract):
    folder = tmp_path / "models"
    args = ["convert", str(contract), "--out", str(tmp_path / "o"), "--semantic", "--ocr", "none"]
    assert main([*args, "--semantic-models", str(folder), "--semantic-download"]) == 0
    assert stand.made == [{"model_dir": str(folder), "download": True}] and stand.checked == 1
    assert main([*args]) == 0
    assert stand.made[-1] == {"model_dir": None, "download": False}


def test_without_semantic_no_namer_is_built(stand, tmp_path, contract):
    assert main(["convert", str(contract), "--out", str(tmp_path / "o")]) == 0
    assert stand.made == [] and stand.namer.calls == []
    assert not (tmp_path / "o" / "names.json").exists()


def test_the_core_commands_never_import_the_names_model_stack(tmp_path, contract):
    """convert and index without --semantic import neither the namer module nor torch (Ruling R4)."""
    root = tmp_path / "docs"
    root.mkdir()
    (root / "a.md").write_text(CONTRACT, encoding="utf8")
    code = f"""
import sys
from ragnaroq.cli import main
assert main(["convert", {str(contract)!r}, "--out", {str(tmp_path / "o")!r}]) == 0
assert main(["index", {str(root)!r}, "--ocr", "none"]) in (0, 2)
bad = [m for m in ("ragnaroq.semantic.namer", "torch", "transformers") if m in sys.modules]
assert not bad, bad
"""
    src = str(Path(ragnaroq.__file__).resolve().parent.parent)
    env = {**os.environ, "PYTHONPATH": src}
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, cwd=tmp_path)
    assert done.returncode == 0, done.stderr


# --- the time limits -----------------------------------------------------------------------------------------


def test_the_time_limits_reach_the_config(stand, tmp_path, contract, monkeypatch):
    seen = {}
    monkeypatch.setattr(
        "ragnaroq.cli.name_outputs",
        lambda out, document, namer, config: seen.update(convert=config, namer=namer),
    )
    code = main(
        ["convert", str(contract), "--out", str(tmp_path / "o"), "--semantic"]
        + ["--semantic-seconds", "7.5", "--semantic-budget", "90"]
    )
    assert code == 0
    assert seen["convert"].names == NamesSettings(seconds=7.5, budget_seconds=90.0)
    assert seen["namer"] is stand.namer

    from ragnaroq import folder as folder_module

    def fake_index(root, config, **kwargs):
        seen.update(index=config, index_namer=kwargs.get("namer"))
        raise folder_module.FolderError("stop")

    monkeypatch.setattr(folder_module, "index", fake_index)
    root = tmp_path / "docs"
    root.mkdir()
    args = ["index", str(root), "--semantic", "--semantic-seconds", "3", "--semantic-budget", "0"]
    assert main(args) == 1
    assert seen["index"].names == NamesSettings(seconds=3.0, budget_seconds=0.0)
    assert seen["index_namer"] is stand.namer


def test_the_default_limits_are_the_settings_defaults(stand, tmp_path, contract, monkeypatch):
    seen = {}
    monkeypatch.setattr(
        "ragnaroq.cli.name_outputs", lambda out, document, namer, config: seen.update(c=config)
    )
    assert main(["convert", str(contract), "--out", str(tmp_path / "o"), "--semantic"]) == 0
    assert seen["c"].names == NamesSettings()
    assert seen["c"].names.budget_seconds is None


@pytest.mark.parametrize(
    ("flag", "value"),
    [
        ("--semantic-seconds", "0"),
        ("--semantic-seconds", "-3"),
        ("--semantic-seconds", "nan"),
        ("--semantic-seconds", "inf"),
        ("--semantic-seconds", "1e999"),
        ("--semantic-seconds", "soon"),
        ("--semantic-budget", "-1"),
        ("--semantic-budget", "nan"),
        ("--semantic-budget", "inf"),
        ("--semantic-budget", "-inf"),
        ("--semantic-budget", "long"),
    ],
)
@pytest.mark.parametrize("command", ["convert", "index"])
def test_a_bad_time_is_a_usage_error_naming_the_flag(command, flag, value, tmp_path, contract, capsys):
    target = [str(tmp_path)] if command == "index" else [str(contract), "--out", str(tmp_path / "o")]
    with pytest.raises(SystemExit) as stopped:
        main([command, *target, "--semantic", flag, value])
    assert stopped.value.code == 2
    err = capsys.readouterr().err
    assert f"argument {flag}" in err and "Traceback" not in err


def test_a_budget_of_zero_is_allowed(stand, tmp_path, contract, capsys):
    """A zero budget is a spent budget: the model is never asked, and the metadata says why."""
    out = tmp_path / "o"
    code = main(["convert", str(contract), "--out", str(out), "--semantic", "--semantic-budget", "0"])
    assert code == 0 and stand.namer.calls == []
    assert "names.budget" in [f.rule for f in metadata_of(out).flags]


def test_the_switches_are_in_the_help_of_index_convert_and_evaluate(capsys):
    for command in ("index", "convert", "evaluate"):
        with pytest.raises(SystemExit) as stopped:
            main([command, "--help"])
        assert stopped.value.code == 0
        text = capsys.readouterr().out
        for flag in ("--semantic ", "--semantic-models", "--semantic-download", "--semantic-seconds"):
            assert flag in text, (command, flag)
        assert "--semantic-budget" in text


# --- convert --semantic --------------------------------------------------------------------------------------


def test_convert_semantic_writes_names_and_labels_its_chunks(stand, tmp_path, contract, capsys):
    out = tmp_path / "o"
    code = main(["convert", str(contract), "--out", str(out), "--semantic"])
    assert code == 0
    meta = metadata_of(out)
    assert [p.text for p in meta.parties] == ["Acme Ltd", "Beta Corp"]
    assert meta.issuers == [] and meta.parties[0].backed_by.startswith("party.")
    chunks = chunks_of(out)
    assert chunks
    for chunk in chunks:
        assert chunk["metadata"]["parties"] == ["Acme Ltd", "Beta Corp"]
        assert chunk["metadata"]["issuer"] == [""]
    # the answer is kept for the next run, under the key the folder would use
    cached = Cached.from_json((out / "names.json").read_bytes())
    document = ragnaroq.Document.model_validate_json((out / "document.json").read_text(encoding="utf8"))
    config = Config()
    key = names_key(document.source.sha256, config.folder_reading_sha256(), reader_identity(stand.namer))
    assert cached is not None and cached.key == key and cached.failure is None
    # the printed summary is the one convert always printed
    assert set(json.loads(capsys.readouterr().out)) == {"summary", "files"}


def test_convert_semantic_changes_nothing_but_the_names(stand, tmp_path, contract):
    plain, named = tmp_path / "plain", tmp_path / "named"
    assert main(["convert", str(contract), "--out", str(plain)]) == 0
    assert main(["convert", str(contract), "--out", str(named), "--semantic"]) == 0
    for name in ("document.md",):
        assert (plain / name).read_bytes() == (named / name).read_bytes()
    before, after = chunks_of(plain), chunks_of(named)
    assert [c["id"] for c in before] == [c["id"] for c in after]
    for old, new in zip(before, after, strict=True):
        assert old["text"] == new["text"] and old["embedding_text"] == new["embedding_text"]
        assert {k: v for k, v in old["metadata"].items() if k not in ("issuer", "parties")} == {
            k: v for k, v in new["metadata"].items() if k not in ("issuer", "parties")
        }
        assert old["metadata"]["parties"] == [""]
    left, right = metadata_of(plain), metadata_of(named)
    assert left.model_dump(exclude={"issuers", "parties", "places", "flags"}) == right.model_dump(
        exclude={"issuers", "parties", "places", "flags"}
    )


def test_convert_semantic_twice_asks_the_model_once(stand, tmp_path, contract):
    out = tmp_path / "o"
    assert main(["convert", str(contract), "--out", str(out), "--semantic"]) == 0
    first = (out / "names.json").read_bytes()
    assert len(stand.namer.calls) == 1
    assert main(["convert", str(contract), "--out", str(out), "--semantic"]) == 0
    assert len(stand.namer.calls) == 1
    assert (out / "names.json").read_bytes() == first  # not even the stored seconds changed
    assert [p.text for p in metadata_of(out).parties] == ["Acme Ltd", "Beta Corp"]
    assert chunks_of(out)[0]["metadata"]["parties"] == ["Acme Ltd", "Beta Corp"]


def test_convert_without_semantic_after_semantic_clears_the_labels(stand, tmp_path, contract):
    out = tmp_path / "o"
    assert main(["convert", str(contract), "--out", str(out), "--semantic"]) == 0
    assert main(["convert", str(contract), "--out", str(out)]) == 0
    assert chunks_of(out)[0]["metadata"]["parties"] == [""] and metadata_of(out).parties == []
    assert (out / "names.json").is_file()  # kept for when the stage is on again
    assert main(["convert", str(contract), "--out", str(out), "--semantic"]) == 0
    assert len(stand.namer.calls) == 1  # and so the stage costs nothing the second time


def test_a_failing_reader_is_flagged_and_said_once_and_does_not_change_the_exit_code(
    stand, tmp_path, contract, capsys
):
    def broken(text):
        raise RuntimeError("model fell over")

    stand.namer.answer = broken
    out = tmp_path / "o"
    code = main(["convert", str(contract), "--out", str(out), "--semantic"])
    assert code == 0
    assert "names.failed" in [f.rule for f in metadata_of(out).flags]
    assert "names model" in capsys.readouterr().err
    assert not (out / "names.json").exists()  # a failure is never cached
    assert chunks_of(out)[0]["metadata"]["parties"] == [""]


def test_index_semantic_names_the_folder(stand, tmp_path):
    root = tmp_path / "docs"
    root.mkdir()
    (root / "contract.md").write_text(CONTRACT, encoding="utf8")
    assert main(["index", str(root), "--ocr", "none", "--semantic"]) in (0, 2)
    assert len(stand.namer.calls) == 1
    lines = (root / ".ragnaroq" / "chunks.jsonl").read_text(encoding="utf8").splitlines()
    assert lines and json.loads(lines[0])["metadata"]["parties"] != []
    assert main(["index", str(root), "--ocr", "none", "--semantic"]) in (0, 2)
    assert len(stand.namer.calls) == 1


def test_semantic_has_no_effect_on_evaluate_and_says_so(stand, tmp_path, capsys):
    empty = tmp_path / "refs"
    empty.mkdir()
    main(["evaluate", str(empty), "--out", str(tmp_path / "e"), "--semantic"])
    assert "--semantic has no effect on evaluate" in capsys.readouterr().err
    assert stand.made == []


# --- name_outputs --------------------------------------------------------------------------------------------


def test_name_outputs_reads_no_source_and_writes_only_what_changed(tmp_path):
    config = Config()
    # a markdown document comes from the file reader, the route the CLI takes
    source = tmp_path / "contract.md"
    source.write_text(CONTRACT, encoding="utf8")
    result = isolation.read_file(source.read_bytes(), "contract.md", config, base=None)
    document = result.document
    out = tmp_path / "o"
    write(document, out, config, result.images)
    source.unlink()  # nothing may read the file again
    namer = FakeNamer(both)
    name_outputs(out, document, namer, config)
    assert len(namer.calls) == 1
    stamps = {n: (out / n).stat().st_mtime_ns for n in ("names.json", "metadata.json", "chunks.jsonl")}
    bytes_before = {n: (out / n).read_bytes() for n in stamps}
    os.utime(out / "names.json", ns=(1, 1))  # a rewrite would move this
    os.utime(out / "metadata.json", ns=(1, 1))
    os.utime(out / "chunks.jsonl", ns=(1, 1))
    name_outputs(out, document, namer, config)
    assert len(namer.calls) == 1
    for name in stamps:
        assert (out / name).stat().st_mtime_ns == 1, f"{name} was written again with nothing changed"
        assert (out / name).read_bytes() == bytes_before[name]
    assert not list(out.glob("*.tmp")) and not [p for p in out.iterdir() if p.name.startswith(".")]
    # a change of the answer (another reader) rewrites exactly the three files
    other = FakeNamer(lambda text: reply(parties=["Acme Ltd"]), version="fake 2")
    name_outputs(out, document, other, config)
    assert [p.text for p in metadata_of(out).parties] == ["Acme Ltd"]
    assert chunks_of(out)[0]["metadata"]["parties"] == ["Acme Ltd"]
    assert Cached.from_json((out / "names.json").read_bytes()).model == "fake fake 2"


def _converted(tmp_path, config):
    source = tmp_path / "contract.md"
    source.write_text(CONTRACT, encoding="utf8")
    result = isolation.read_file(source.read_bytes(), "contract.md", config, base=None)
    out = tmp_path / "o"
    write(result.document, out, config, result.images)
    return result.document, out


def test_a_change_of_chunk_size_asks_the_model_nothing(tmp_path):
    document, out = _converted(tmp_path, Config())
    namer = FakeNamer(both)
    name_outputs(out, document, namer, Config())
    name_outputs(out, document, namer, Config(chunk_chars=Config().chunk_chars // 2))
    assert len(namer.calls) == 1


def test_a_second_run_drops_the_names_flags_of_the_first(tmp_path):
    document, out = _converted(tmp_path, Config())

    def broken(_):
        raise RuntimeError("no model")

    name_outputs(out, document, FakeNamer(broken), Config())
    assert [f.rule for f in metadata_of(out).flags if f.rule.startswith("names.")] == ["names.failed"]
    name_outputs(out, document, FakeNamer(both), Config())
    assert [f.rule for f in metadata_of(out).flags if f.rule.startswith("names.")] == []
    assert [p.text for p in metadata_of(out).parties] == ["Acme Ltd", "Beta Corp"]


def test_rewritten_files_keep_the_modes_a_plain_write_gives(tmp_path):
    document, out = _converted(tmp_path, Config())
    plain = (out / "document.json").stat().st_mode & 0o777
    name_outputs(out, document, FakeNamer(both), Config())
    for name in ("names.json", "metadata.json", "chunks.jsonl"):
        assert (out / name).stat().st_mode & 0o777 == plain, name


def test_a_names_json_that_is_a_fifo_is_not_read(tmp_path):
    document, out = _converted(tmp_path, Config())
    os.mkfifo(out / "names.json")
    namer = FakeNamer(both)
    name_outputs(out, document, namer, Config())  # would block forever if the FIFO were read
    assert len(namer.calls) == 1 and (out / "names.json").is_file()
