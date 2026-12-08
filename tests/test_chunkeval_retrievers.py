"""evaluate --chunking with retrievers: BM25 as before, vectors from an embedder, and the two fused by
reciprocal rank fusion. The embedders here are fakes: no model is loaded."""

import json
import sys
from dataclasses import asdict
from pathlib import Path

import pytest

from ragnaroq import Config
from ragnaroq.chunkeval import run_chunking, write_chunking
from ragnaroq.cli import main
from ragnaroq.serve.fusion import RRF_K, rrf

ROOT = Path(__file__).parent.parent
GENERATED = ROOT / "references" / "chunking" / "generated"
QUESTIONS = ROOT / "references" / "chunking" / "generated.questions.jsonl"
# The generated set's report as the code made it before there were retrievers to choose.
GOLDEN = json.loads((Path(__file__).parent / "golden" / "chunking-generated.json").read_text(encoding="utf8"))

# One chunk each: its heading, then one sentence.
DOCS = {
    "a.md": ("Alpha", "Alpha notes on the levy."),
    "b.md": ("Beta", "Beta notes on the filing."),
    "c.md": ("Gamma", "Leases of land are outside the scheme."),
    "d.md": ("Delta", "Returns are due by the end of July."),
}
ASKED = [
    {"question": "deadline for returns", "path": "d.md", "answer": "Returns are due by the end of July"},
    {"question": "renting ground", "path": "c.md", "answer": "Leases of land are outside the scheme"},
]


def _folder(tmp_path: Path) -> tuple[Path, Path]:
    docs = tmp_path / "docs"
    docs.mkdir()
    for name, (heading, body) in DOCS.items():
        (docs / name).write_text(f"# {heading}\n\n{body}\n", encoding="utf8")
    questions = tmp_path / "q.jsonl"
    questions.write_text("".join(json.dumps(row) + "\n" for row in ASKED), encoding="utf8")
    return docs, questions


class TableEmbedder:
    """Vectors chosen by hand: a passage's by the heading its chunk starts with, a query's by its text."""

    key = "table-2"
    dims = 2
    PASSAGES = {"Alpha": (1.0, 0.0), "Beta": (0.0, 1.0), "Gamma": (0.6, 0.8), "Delta": (0.0, 1.0)}
    QUERIES = {"deadline for returns": (0.0, 1.0), "renting ground": (1.0, 0.0)}

    def embed_passages(self, texts):
        import numpy as np

        return np.array([self.PASSAGES[text.split()[0]] for text in texts], dtype=np.float32)

    def embed_query(self, text):
        import numpy as np

        return np.array(self.QUERIES[text], dtype=np.float32)


def test_rrf_merges_and_breaks_ties_deterministically():
    # 0 and 2 hold the same two ranks, so the same score, 1/61 + 1/63; the first ranking puts 0 first. 1 has
    # 2/62, which is less.
    assert rrf([[0, 1, 2], [2, 1, 0]], k=60) == [0, 2, 1]
    # A ranking that lacks an item adds nothing for it: 1 has 1/62 + 1/61, 3 has 1/61 and 4 has 1/62.
    assert rrf([[3, 1], [1, 4]], k=60) == [1, 3, 4]
    # A tie between an item of the first ranking and one it lacks: the first ranking's item goes first, even
    # with the higher index.
    assert rrf([[2], [1]], k=60) == [2, 1]
    # A tie between two items the first ranking lacks: the lower index goes first.
    assert rrf([[5], [7, 6], [6, 7]], k=60) == [6, 7, 5]
    # 1 is third in both rankings; 0 and 2 are first in one each. At k = 60, 1 has 2/63 and leads 0 and 2,
    # at 1/61; then 5 and 6, at 1/62. At k = 1, 0, 1 and 2 all have 1/2, so the first ranking orders them.
    assert rrf([[0, 5, 1], [2, 6, 1]], k=60) == [1, 0, 2, 5, 6]
    assert rrf([[0, 5, 1], [2, 6, 1]], k=1) == [0, 1, 2, 5, 6]
    # 0 has 1/61 + 1/67 + 1/62 and 1 has 1/62 + 1/61 + 1/67: equal, though adding them one by one in those
    # orders gives 1 the larger float. Equal sums tie, so the first ranking puts 0 first.
    rankings = [[0, 1], [1, 2, 3, 4, 5, 6, 0], [7, 0, 8, 9, 10, 11, 1]]
    assert rrf(rankings, k=60) == [0, 1, 7, 2, 3, 8, 4, 9, 5, 10, 6, 11]
    assert rrf([]) == [] and rrf([[], []]) == []


def test_the_fusion_constant_is_the_one_chosen_on_the_tuning_set():
    assert RRF_K == 20
    # 0 is first in one ranking; 1 is 30th in both. At k = 20, 0 has 1/21 and leads 1, at 2/50; at k = 60,
    # 1 has 2/90 and leads 0, at 1/61. A call without k fuses at RRF_K.
    rankings = [[0, *range(100, 128), 1], [*range(200, 229), 1]]
    assert rankings[0].index(1) == rankings[1].index(1) == 29
    assert rrf(rankings).index(0) < rrf(rankings).index(1)
    assert rrf(rankings, k=60).index(1) < rrf(rankings, k=60).index(0)


def _scores_and_missing(out: Path) -> dict:
    data = json.loads((out / "chunking.json").read_text(encoding="utf8"))
    return {"scores": data["scores"], "missing": data["missing"]}


def test_default_report_is_unchanged(tmp_path, capsys):
    """With the default arguments, and with --retriever bm25, the report is the one made before."""
    expected = {"scores": GOLDEN["scores"], "missing": GOLDEN["missing"]}
    write_chunking(run_chunking(GENERATED, QUESTIONS, Config()), tmp_path / "python")
    assert _scores_and_missing(tmp_path / "python") == expected
    out = tmp_path / "cli"
    argv = ["evaluate", str(GENERATED), "--chunking", str(QUESTIONS), "--out", str(out)]
    assert main([*argv, "--retriever", "bm25"]) == 0
    assert _scores_and_missing(out) == expected
    assert list(json.loads(capsys.readouterr().out)["scores"]) == ["0.3", "0.4"]


def test_vector_and_hybrid_scores_appear_with_a_fake_embedder(monkeypatch):
    pytest.importorskip("numpy")
    from fakes_embed import HashingEmbedder

    from ragnaroq import chunkeval

    made = []  # the current chunker's chunks, as run_chunking cuts them
    cut = chunkeval.to_chunks

    def recording(*args, **kwargs):
        chunks = cut(*args, **kwargs)
        made.extend(chunks)
        return chunks

    monkeypatch.setattr(chunkeval, "to_chunks", recording)
    embedder = HashingEmbedder()
    report = run_chunking(
        GENERATED, QUESTIONS, Config(), retrievers=("hybrid", "bm25", "vector"), embedder=embedder
    )
    assert list(report.scores) == ["0.3", "0.4", "0.4/vector", "0.4/hybrid"]
    assert {name: asdict(report.scores[name]) for name in ("0.3", "0.4")} == GOLDEN["scores"]
    assert report.missing == GOLDEN["missing"]
    # The chunks are embedded once, in file order; each question once, for both retrievers.
    assert made and embedder.passages == [[chunk["embedding_text"] for chunk in made]]
    assert embedder.queries == [q.question for q in report.questions]
    bm25 = report.scores["0.4"]
    for name in ("0.4/vector", "0.4/hybrid"):
        score = report.scores[name]
        assert (score.chunks, score.mean_chars) == (bm25.chunks, bm25.mean_chars)
        assert len(score.ranks) == len(report.questions) and score.top1 > 0


def test_vector_ranks_by_cosine_and_hybrid_fuses_it_with_bm25(tmp_path):
    pytest.importorskip("numpy")
    docs, questions = _folder(tmp_path)
    report = run_chunking(
        docs, questions, Config(), retrievers=("bm25", "vector", "hybrid"), embedder=TableEmbedder()
    )
    # "deadline for returns": BM25 finds "returns" in d.md alone, so d.md is first. Its vector ties with
    # b.md's, and the lower index, b.md, goes first: d.md is second. Fused, d.md has 1/(k+1) + 1/(k+2) and
    # b.md only 1/(k+1): d.md is first.
    # "renting ground": no chunk holds a word of it, so BM25 scores every chunk 0 and ranks them by index:
    # c.md is third. Its vector is second to a.md's. Fused, a chunk holding no word of the question has no
    # BM25 rank at all, so the vector order stands: c.md is second.
    assert report.scores["0.4"].ranks == [1, 3]
    assert report.scores["0.4/vector"].ranks == [2, 2]
    assert report.scores["0.4/hybrid"].ranks == [1, 2]
    assert report.scores["0.4/vector"].mrr == 0.5 and report.scores["0.4/hybrid"].mrr == 0.75
    only = run_chunking(docs, questions, Config(), retrievers=("vector",), embedder=TableEmbedder())
    assert list(only.scores) == ["0.4/vector"] and only.scores["0.4/vector"].ranks == [2, 2]


def test_vector_retriever_without_an_embedder_is_an_error_naming_ragnaroq_embed(
    tmp_path, capsys, monkeypatch
):
    from ragnaroq import chunkeval

    docs, questions = _folder(tmp_path)
    read = []
    monkeypatch.setattr(chunkeval, "read_bytes", lambda data, name, *args, **kwargs: read.append(name))
    for retrievers in (("vector",), ("bm25", "hybrid")):
        with pytest.raises(ValueError, match=r"retriever needs embeddings, from ragnaroq\[embed\]"):
            run_chunking(docs, questions, Config(), retrievers=retrievers)
    # The command makes the local embedder, which without the extra stops before anything is read.
    monkeypatch.setitem(sys.modules, "torch", None)
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "hub"))
    out = tmp_path / "out"
    argv = ["evaluate", str(docs), "--chunking", str(questions), "--out", str(out)]
    assert main([*argv, "--retriever", "bm25", "--retriever", "vector"]) == 1
    captured = capsys.readouterr()
    assert captured.out == "" and "ragnaroq[embed]" in json.loads(captured.err)["error"]
    assert not out.exists() and read == []  # said before a file is read


def test_an_unknown_retriever_or_none_is_an_error(tmp_path):
    docs, questions = _folder(tmp_path)
    names = "the retrievers are bm25, vector, hybrid"
    with pytest.raises(ValueError, match=f"^unknown retriever 'auto'; {names}$"):
        run_chunking(docs, questions, Config(), retrievers=("bm25", "auto"))
    with pytest.raises(ValueError, match=f"^no retriever; {names}$"):
        run_chunking(docs, questions, Config(), retrievers=())
