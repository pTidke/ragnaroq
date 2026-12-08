"""Measure chunkers: rank each chunker's chunks for a set of questions and score where the answer lands.
BM25 ranks the chunks of both chunkers; the current chunker's can also be ranked by their vectors, or by
the two fused."""

import json
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from ..config import Config
from ..export.chunks import to_chunks
from ..jsonl import has_lone_surrogate, read_rows
from ..readers import ReaderRefused, detect, read_bytes
from ..serve.fusion import rrf
from .baseline import baseline_chunks
from .bm25 import BM25

if TYPE_CHECKING:
    from ..serve.embed import Embedder

RETRIEVERS = ("bm25", "vector", "hybrid")  # in the order the report lists their scores


@dataclass
class Question:
    question: str
    path: str
    answer: str


@dataclass
class ChunkerScore:
    top1: int
    top3: int
    top10: int
    mrr: float
    mean_chars: float
    chunks: int
    ranks: list[int | None]


@dataclass
class ChunkingReport:
    questions: list[Question]
    scores: dict[str, ChunkerScore]  # "0.3" and "0.4" by BM25; "0.4/vector" and "0.4/hybrid"
    missing: list[int]
    unread: dict[str, str] = field(default_factory=dict)  # path -> why a file could not be read


def load_questions(path: Path) -> list[Question]:
    questions = []
    for number, row in read_rows(path):
        if not isinstance(row, dict):
            raise ValueError(f"line {number}: expected a JSON object")
        values = {}
        for key in ("question", "path", "answer"):
            if not isinstance(row.get(key), str):
                raise ValueError(f"line {number}: missing field {key!r}")
            if not row[key].split():
                raise ValueError(f"line {number}: empty {key}")
            if has_lone_surrogate(row[key]):
                raise ValueError(f"line {number}: {key} holds a character that is not text")
            values[key] = row[key]
        questions.append(Question(**values))
    return questions


def is_hit(chunk: dict, question: Question) -> bool:
    if chunk["metadata"]["path"] != question.path:
        return False
    return " ".join(question.answer.split()) in " ".join(chunk["text"].split())


def _files(folder: Path):
    for path in sorted(folder.rglob("*")):
        relative = path.relative_to(folder)
        if any(part.startswith(".") for part in relative.parts) or not path.is_file():
            continue
        yield path, relative.as_posix()


def _score(chunks: list[dict], questions: list[Question], rankings: Iterable[Sequence[int]]) -> ChunkerScore:
    """Each question's rank is the place, from 1, of the first chunk holding its answer in its ranking of
    `chunks` (by index), or None when none does."""
    ranks: list[int | None] = []
    for question, ranking in zip(questions, rankings, strict=True):
        found = None
        for position, index in enumerate(ranking, start=1):
            if is_hit(chunks[index], question):
                found = position
                break
        ranks.append(found)
    return ChunkerScore(
        top1=sum(1 for r in ranks if r is not None and r <= 1),
        top3=sum(1 for r in ranks if r is not None and r <= 3),
        top10=sum(1 for r in ranks if r is not None and r <= 10),
        mrr=sum(1 / r for r in ranks if r) / len(ranks) if ranks else 0.0,
        mean_chars=sum(len(c["text"]) for c in chunks) / len(chunks) if chunks else 0.0,
        chunks=len(chunks),
        ranks=ranks,
    )


def _vectors(chunks: list[dict], questions: list[Question], embedder: "Embedder") -> list[list[int]]:
    """For each question, every chunk by the cosine of its `embedding_text` with the question, highest
    first, and the lower index first among equal scores. The chunks are embedded once, in file order."""
    import numpy as np

    passages = embedder.embed_passages([chunk["embedding_text"] for chunk in chunks])
    rankings = []
    for question in questions:
        cosines = passages @ embedder.embed_query(question.question)
        rankings.append(np.argsort(-cosines, kind="stable").tolist())
    return rankings


def _retrievers(retrievers: Sequence[str], embedder: "Embedder | None") -> list[str]:
    """The retrievers asked for, each once, in the order of RETRIEVERS; a ValueError for a wrong one."""
    for name in retrievers:
        if name not in RETRIEVERS:
            raise ValueError(f"unknown retriever {name!r}; the retrievers are {', '.join(RETRIEVERS)}")
    chosen = [name for name in RETRIEVERS if name in retrievers]
    if not chosen:
        raise ValueError(f"no retriever; the retrievers are {', '.join(RETRIEVERS)}")
    for name in chosen:
        if name != "bm25" and embedder is None:
            raise ValueError(f"the {name} retriever needs embeddings, from ragnaroq[embed]; use bm25")
    return chosen


def run_chunking(
    folder: Path,
    questions: Path,
    config: Config,
    retrievers: Sequence[str] = ("bm25",),
    embedder: "Embedder | None" = None,
) -> ChunkingReport:
    """Score where each question's answer lands. bm25 scores both chunkers ("0.3" and "0.4"); vector and
    hybrid, which need `embedder`, score the current chunker's chunks only ("0.4/vector", "0.4/hybrid").
    Hybrid fuses the BM25 and vector rankings by reciprocal rank fusion. A wrong retriever, or vector or
    hybrid without an embedder, is a ValueError before any file is read."""
    chosen = _retrievers(retrievers, embedder)
    folder = Path(folder)
    if not folder.is_dir():
        raise ValueError(f"{folder} is not a folder.")
    asked = load_questions(questions)
    unread: dict[str, str] = {}
    old: list[dict] = []
    new: list[dict] = []
    for path, name in _files(folder):
        data = path.read_bytes()
        if detect(name, data) is None:
            continue
        try:
            document = read_bytes(data, name, config, engines=[], base=folder).document
        except ReaderRefused:
            continue
        except Exception as error:  # a missing library or a corrupt file loses that file, not the run
            unread[name] = str(getattr(error, "message", None) or error) or type(error).__name__
            continue
        old.extend(baseline_chunks(document, config, path=name))
        new.extend(to_chunks(document, config, path=name))
    missing = [i for i, q in enumerate(asked) if not any(is_hit(c, q) for c in new)]
    scores: dict[str, ChunkerScore] = {}
    current = BM25([chunk["embedding_text"] for chunk in new])
    if "bm25" in chosen:
        baseline = BM25([chunk["embedding_text"] for chunk in old])
        scores["0.3"] = _score(old, asked, (baseline.rank(q.question) for q in asked))
        scores["0.4"] = _score(new, asked, (current.rank(q.question) for q in asked))
    if "vector" in chosen or "hybrid" in chosen:
        vectors = _vectors(new, asked, embedder)
        if "vector" in chosen:
            scores["0.4/vector"] = _score(new, asked, vectors)
        if "hybrid" in chosen:
            # The BM25 ranking holds only the chunks that hold a word of the question, as search's does.
            # The rest all score 0, so their order would be their index alone: they add nothing.
            fused = (
                rrf([[index for index, _ in current.top(q.question, len(new))], ranking])
                for q, ranking in zip(asked, vectors, strict=True)
            )
            scores["0.4/hybrid"] = _score(new, asked, fused)
    return ChunkingReport(questions=asked, scores=scores, missing=missing, unread=unread)


def _share(count: int, total: int) -> str:
    return f"{count} ({count / total:.0%})" if total else f"{count}"


def write_chunking(report: ChunkingReport, out: Path) -> dict[str, Path]:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    total = len(report.questions)
    data = {
        "questions": [asdict(q) for q in report.questions],
        "scores": {name: asdict(score) for name, score in report.scores.items()},
        "missing": report.missing,
        "unread": report.unread,
    }
    lines = [
        "# Chunking evaluation",
        "",
        f"{total} questions.",
        "",
        "| Chunker | Top 1 | Top 3 | Top 10 | MRR | Mean chars | Chunks |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for name, s in report.scores.items():
        lines.append(
            f"| {name} | {_share(s.top1, total)} | {_share(s.top3, total)} | {_share(s.top10, total)} "
            f"| {s.mrr:.3f} | {s.mean_chars:.0f} | {s.chunks} |"
        )
    if report.unread:
        lines += ["", "## Files not read", ""]
        lines += [f"- {name}: {why}" for name, why in report.unread.items()]
    lines += ["", "## Questions", ""]
    for i, q in enumerate(report.questions):
        ranks = ", ".join(
            f"{name} {s.ranks[i] if s.ranks[i] is not None else 'none'}" for name, s in report.scores.items()
        )
        flag = " (answer in no 0.4 chunk)" if i in report.missing else ""
        lines.append(f"- {q.question} [{q.path}]: rank {ranks}{flag}")
    json_path = out / "chunking.json"
    md_path = out / "chunking.md"
    json_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf8")
    return {"json": json_path, "markdown": md_path}
