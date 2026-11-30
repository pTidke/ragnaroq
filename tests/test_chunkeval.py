import functools
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

from ragnaroq import Config
from ragnaroq.chunkeval import Question, is_hit, load_questions, run_chunking
from ragnaroq.chunkeval.baseline import baseline_chunks
from ragnaroq.chunkeval.bm25 import BM25
from ragnaroq.cli import main
from ragnaroq.export.chunks import to_chunks, to_jsonl
from ragnaroq.readers import read_bytes

ROOT = Path(__file__).parent.parent
DEMO = ROOT / "references" / "demo"
GOLDEN = Path(__file__).parent / "golden" / "baseline-0.3"


def test_the_baseline_is_0_3s_chunker_byte_for_byte():
    goldens = sorted(GOLDEN.glob("*.jsonl"))
    assert goldens
    for golden in goldens:
        name = golden.name[: -len(".jsonl")]
        document = read_bytes((DEMO / name).read_bytes(), name, Config(), base=DEMO).document
        assert to_jsonl(baseline_chunks(document, Config())) == golden.read_text(encoding="utf8")


def test_bm25_ranks_the_document_with_the_rare_word_first():
    docs = ["the tax year starts in april", "the tax return is due", "a proviso to section 10"]
    assert BM25(docs).rank("proviso section")[0] == 2


def test_a_hit_is_a_chunk_of_the_same_file_holding_the_passage_whitespace_aside():
    chunk = {"text": "Deduction  may be\nclaimed until 31 March.", "metadata": {"path": "a.md"}}
    assert is_hit(chunk, Question("q", "a.md", "may be claimed until 31 March"))
    assert not is_hit(chunk, Question("q", "b.md", "may be claimed until 31 March"))


def _folder(tmp_path, answer="The rate is 5 per cent"):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "a.md").write_text("# Rates\n\nThe rate is 5 per cent for small firms.\n")
    q = tmp_path / "q.jsonl"
    q.write_text('{"question": "rate for small firms?", "path": "a.md", "answer": "' + answer + '"}\n\n')
    return tmp_path / "docs", q


def test_evaluate_chunking_scores_both_chunkers_on_the_same_questions(tmp_path):
    docs, q = _folder(tmp_path)
    report = run_chunking(docs, q, Config())
    assert set(report.scores) == {"0.3", "0.4"} and report.missing == []
    assert report.scores["0.3"].top1 == 1 and report.scores["0.3"].mrr == 1.0


def test_a_question_line_missing_a_field_names_its_line_number(tmp_path):
    q = tmp_path / "q.jsonl"
    q.write_text('{"question": "a", "path": "a.md", "answer": "b"}\n{"question": "a"}\n')
    with pytest.raises(ValueError, match="line 2"):
        load_questions(q)


def test_the_evaluate_command_writes_the_chunking_report(tmp_path, capsys):
    docs, q = _folder(tmp_path)
    out = tmp_path / "out"
    assert main(["evaluate", str(docs), "--chunking", str(q), "--out", str(out)]) == 0
    assert (out / "chunking.md").exists() and (out / "chunking.json").exists()
    (tmp_path / "two").mkdir()
    _, q2 = _folder(tmp_path / "two", "nothing like this")
    assert main(["evaluate", str(tmp_path / "two" / "docs"), "--chunking", str(q2), "--out", str(out)]) == 1


def test_the_chunking_evaluation_runs_as_a_module(tmp_path):
    docs, q = _folder(tmp_path)
    out = tmp_path / "out"
    run = subprocess.run(
        [
            sys.executable,
            "-m",
            "ragnaroq.cli",
            "evaluate",
            str(docs),
            "--chunking",
            str(q),
            "--out",
            str(out),
        ],
        capture_output=True,
        text=True,
    )
    assert run.returncode == 0, run.stderr
    assert (out / "chunking.md").exists()


PUBLIC = ROOT / "references" / "chunking" / "public"


@functools.cache
def read_public(name):
    return read_bytes((PUBLIC / name).read_bytes(), name, Config(), engines=[], base=PUBLIC).document


def test_every_held_out_answer_is_in_its_document_once():
    questions = load_questions(PUBLIC / "../public.questions.jsonl")
    assert len(questions) >= 40
    for q in questions:
        text = " ".join(" ".join(line.text for line in read_public(q.path).lines()).split())
        assert text.count(" ".join(q.answer.split())) == 1, q.question


GENERATED = ROOT / "references" / "chunking" / "generated"


def load_generator():
    path = ROOT / "references" / "chunking" / "make_generated.py"
    spec = importlib.util.spec_from_file_location("make_generated", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@functools.cache
def read_generated(name):
    return read_bytes((GENERATED / name).read_bytes(), name, Config(), engines=[], base=GENERATED).document


def test_the_generated_set_is_made_again_byte_for_byte(tmp_path):
    load_generator().make_generated(tmp_path)
    made_files = sorted(tmp_path.iterdir())
    assert len(made_files) == len(list(GENERATED.iterdir()))
    for made in made_files:
        assert made.read_bytes() == (GENERATED / made.name).read_bytes(), made.name


def test_every_generated_answer_is_in_its_document_once():
    questions = load_questions(GENERATED / "../generated.questions.jsonl")
    assert len(questions) >= 30
    per_file = {}
    for q in questions:
        per_file[q.path] = per_file.get(q.path, 0) + 1
        text = " ".join(" ".join(line.text for line in read_generated(q.path).lines()).split())
        assert text.count(" ".join(q.answer.split())) == 1, q.question
        if not q.path.endswith((".xlsx", ".csv")):  # a sheet answer is one cell, which is short
            assert len(q.answer) >= 40, q.question
    assert len(per_file) == len(list(GENERATED.iterdir()))
    assert min(per_file.values()) >= 3


def test_every_generated_answer_is_whole_in_a_0_4_chunk():
    questions = load_questions(GENERATED / "../generated.questions.jsonl")
    held = set()
    for name in sorted({q.path for q in questions}):
        document = read_generated(name)
        held |= {(name, " ".join(c["text"].split())) for c in to_chunks(document, Config(), path=name)}
    for q in questions:
        answer = " ".join(q.answer.split())
        assert any(path == q.path and answer in text for path, text in held), q.question


def test_a_sheet_question_asks_one_thing_and_its_answer_is_one_cell():
    sheet = [q for q in load_questions(GENERATED / "../generated.questions.jsonl") if q.path == "rates.xlsx"]
    cells = {line.text for line in read_generated("rates.xlsx").lines()}
    for q in sheet:
        assert q.answer in cells, q.question
        assert " and " not in q.question, q.question


def test_no_generated_question_asks_two_things():
    for q in load_questions(GENERATED / "../generated.questions.jsonl"):
        assert " and who " not in q.question and " and what " not in q.question, q.question


def test_a_question_with_an_empty_or_blank_answer_is_refused_naming_its_line(tmp_path):
    for blank in ("", "   ", "\\t"):
        q = tmp_path / "q.jsonl"
        q.write_text(
            '{"question": "a", "path": "a.md", "answer": "b"}\n'
            '{"question": "parking", "path": "a.md", "answer": "' + blank + '"}\n'
        )
        with pytest.raises(ValueError, match="line 2: empty answer"):
            load_questions(q)
    q.write_text('{"question": " ", "path": "a.md", "answer": "b"}\n')
    with pytest.raises(ValueError, match="line 1: empty question"):
        load_questions(q)


def test_evaluate_chunking_of_a_folder_that_is_not_there_says_so(tmp_path, capsys):
    _, q = _folder(tmp_path)
    out = tmp_path / "out"
    nowhere = tmp_path / "nowhere"
    assert main(["evaluate", str(nowhere), "--chunking", str(q), "--out", str(out)]) == 1
    captured = capsys.readouterr()
    assert captured.out == "" and "nowhere" in json.loads(captured.err)["error"]
    assert not out.exists()
    (tmp_path / "afile").write_text("x", encoding="utf8")
    assert main(["evaluate", str(tmp_path / "afile"), "--chunking", str(q), "--out", str(out)]) == 1
    assert "is not a folder" in json.loads(capsys.readouterr().err)["error"]
    with pytest.raises(ValueError, match="is not a folder"):
        run_chunking(nowhere, q, Config())


def test_a_file_whose_reader_is_missing_is_said_and_its_questions_are_missing(tmp_path, capsys, monkeypatch):
    from ragnaroq import chunkeval
    from ragnaroq.readers import ReaderUnavailable

    docs, q = _folder(tmp_path)

    def unavailable(data, name, config, **kwargs):
        raise ReaderUnavailable("The md reader needs markdown-it: pip install 'ragnaroq[formats]'")

    monkeypatch.setattr(chunkeval, "read_bytes", unavailable)
    out = tmp_path / "out"
    assert main(["evaluate", str(docs), "--chunking", str(q), "--out", str(out)]) == 1
    captured = capsys.readouterr()
    assert "Traceback" not in captured.err
    assert "a.md" in captured.err and "ragnaroq[formats]" in captured.err
    printed = json.loads(captured.out)
    assert printed["missing"] == [0] and printed["unread"] == ["a.md"]
    report = run_chunking(docs, q, Config())
    assert report.missing == [0] and report.unread == {
        "a.md": "The md reader needs markdown-it: pip install 'ragnaroq[formats]'"
    }


def test_a_corrupt_file_in_the_folder_does_not_stop_the_evaluation(tmp_path, monkeypatch):
    from ragnaroq import chunkeval

    docs, q = _folder(tmp_path)
    (docs / "b.md").write_text("# B\n\nsomething else\n")
    real = chunkeval.read_bytes

    def broken(data, name, config, **kwargs):
        if name == "b.md":
            raise KeyError("corrupt")
        return real(data, name, config, **kwargs)

    monkeypatch.setattr(chunkeval, "read_bytes", broken)
    report = run_chunking(docs, q, Config())
    assert report.missing == [] and list(report.unread) == ["b.md"]


def test_a_question_line_that_is_not_utf8_names_its_line(tmp_path):
    q = tmp_path / "q.jsonl"
    q.write_bytes(b'{"question": "a", "path": "a.md", "answer": "b"}\n\xff\xfe\n')
    with pytest.raises(ValueError, match=r"^line 2: not UTF-8"):
        load_questions(q)


def test_question_lines_are_split_on_newline_only(tmp_path):
    q = tmp_path / "q.jsonl"
    good = json.dumps({"question": "a b\x85c", "path": "a.md", "answer": "b"}, ensure_ascii=False)
    q.write_bytes(good.encode() + b"\n{oops\n")
    with pytest.raises(ValueError, match=r"^line 2: not valid JSON"):
        load_questions(q)
    q.write_bytes(good.encode() + b"\n")
    assert load_questions(q)[0].question == "a b\x85c"


def test_a_deeply_nested_question_line_names_its_line(tmp_path):
    q = tmp_path / "q.jsonl"
    q.write_bytes(b'{"question": "a", "path": "a.md", "answer": "b"}\n' + b"[" * 200000 + b"\n")
    with pytest.raises(ValueError, match=r"^line 2: nested too deeply"):
        load_questions(q)


def test_a_question_with_a_lone_surrogate_is_refused_naming_its_line(tmp_path):
    q = tmp_path / "q.jsonl"
    q.write_bytes(
        b'{"question": "a", "path": "a.md", "answer": "b"}\n'
        b'{"question": "a\\ud800", "path": "a.md", "answer": "b"}\n'
    )
    with pytest.raises(ValueError, match=r"^line 2: "):
        load_questions(q)
