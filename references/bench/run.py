"""Time RAGnaroq on the files of `make_corpus.py`, and print the times as a table.

    python references/bench/run.py DIR [--only text --only search] [--json OUT.json] [-- --jobs 1]

Run it with nothing else running. Each measure starts the command line as a user does, in a process of its
own, and times it from start to end; its processor time and peak memory are those the system counts for that
process and every program it started and waited for. What follows `--` is passed on to `convert` and `index`.
To time another version, put its `src` folder on PYTHONPATH.

- `text`: `convert` on 60 pages with a text layer, each cross-checked by OCR.
- `scan`: `convert` on 20 scanned pages.
- `mixed`: `index` on 200 Word, Excel, HTML and Markdown files.
- `search`: `search` on 50,000 chunks by keyword, the median of five questions, each in a new process.
- `embed`: the vectors of 2,000 chunks. Only when `--embed-models` names the embedding model's folder.
"""

import argparse
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import ragnaroq
from ragnaroq import folder

CLI = [sys.executable, "-c", "import sys; from ragnaroq.cli import main; sys.exit(main())"]
QUESTIONS = (
    "when must the notice be filed",
    "termination of the agreement by either party",
    "standard deduction amount",
    "public meeting of the advisory committee",
    "interest on late payment",
)
EMBEDDED = 2_000


@dataclass
class Measure:
    name: str
    unit: str
    count: int  # pages, files, searches or chunks
    wall: float  # seconds
    cpu: float  # seconds of processor time, of the command and all it started
    memory: float  # peak resident MiB of the largest single process

    @property
    def rate(self) -> float:
        return self.count / self.wall


def timed(arguments: list[str]) -> tuple[float, float, float]:
    """Run the command line, and give its wall time, processor time and peak memory. Exit codes 1 and 2 say
    what became of the files, so only a run that wrote no result fails the measure."""
    with tempfile.TemporaryFile() as said, tempfile.TemporaryFile() as noted:
        started = time.perf_counter()
        process = subprocess.Popen([*CLI, *arguments], stdout=said, stderr=noted, stdin=subprocess.DEVNULL)
        _, status, used = os.wait4(process.pid, 0)
        wall = time.perf_counter() - started
        process.returncode = os.waitstatus_to_exitcode(status)
        said.seek(0)
        if not said.read().strip():
            noted.seek(0)
            raise RuntimeError(f"{arguments[0]} failed: {noted.read().decode(errors='replace')[-600:]}")
    scale = 1024 * 1024 if sys.platform == "darwin" else 1024
    return wall, used.ru_utime + used.ru_stime, used.ru_maxrss / scale


def pages_of(pdf: Path) -> int:
    from pypdf import PdfReader

    return len(PdfReader(pdf).pages)


def measure(corpus: Path, name: str, options: list[str], models: str | None = None) -> Measure:
    with tempfile.TemporaryDirectory() as made:
        out = Path(made) / "out"
        if name in ("text", "scan"):
            pdf = corpus / f"{name}.pdf"
            return Measure(
                name, "pages", pages_of(pdf), *timed(["convert", str(pdf), "--out", str(out), *options])
            )
        if name == "mixed":
            shutil.copytree(corpus / "mixed", out)
            count = sum(1 for _ in out.iterdir())
            return Measure(name, "files", count, *timed(["index", str(out), *options]))
        if name == "search":
            runs = [
                timed(["search", str(corpus / "search"), question, "--retriever", "bm25", "--json"])
                for question in QUESTIONS
            ]
            wall, cpu, memory = (statistics.median(column) for column in zip(*runs, strict=True))
            return Measure(name, "searches", 1, wall, cpu, memory)
        rows = (corpus / "search" / folder.STATE / "chunks.jsonl").read_text(encoding="utf8").splitlines()
        texts = [json.loads(row)["embedding_text"] for row in rows[:EMBEDDED]]
        from ragnaroq.serve.embed import LocalEmbedder

        embedder = LocalEmbedder(model_dir=models)
        embedder.embed_passages(texts[:32])  # the model is loaded before the clock starts
        started, cpu = time.perf_counter(), time.process_time()
        embedder.embed_passages(texts)
        wall, cpu = time.perf_counter() - started, time.process_time() - cpu
        return Measure(name, "chunks", len(texts), wall, cpu, 0.0)


def table(measures: list[Measure]) -> str:
    out = [
        "| Measure | Count | Wall (s) | Rate (a second) | Processor time (s) | Peak memory (MiB) |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for m in measures:
        memory = f"{m.memory:,.0f}" if m.memory else ""
        out.append(
            f"| {m.name} | {m.count} {m.unit} | {m.wall:.2f} | {m.rate:.2f} | {m.cpu:.1f} | {memory} |"
        )
    return "\n".join(out)


def main() -> int:
    given = sys.argv[1:]
    cut = given.index("--") if "--" in given else len(given)
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("dir", type=Path)
    names = ("text", "scan", "mixed", "search", "embed")
    parser.add_argument("--only", action="append", choices=names, help="Repeat for several (default: all)")
    parser.add_argument("--embed-models", help="Folder with the embedding model's files")
    parser.add_argument("--json", type=Path, help="Write the numbers here too")
    args = parser.parse_args(given[:cut])
    chosen = args.only or [name for name in names if name != "embed" or args.embed_models]
    measures = []
    for name in chosen:
        measures.append(measure(args.dir, name, given[cut + 1 :], args.embed_models))
        print(f"{name}: {measures[-1].wall:.2f} s", file=sys.stderr, flush=True)
    print(f"ragnaroq {ragnaroq.__version__}, Python {platform.python_version()}, {os.cpu_count()} CPUs\n")
    print(table(measures))
    if args.json:
        rows = [{**asdict(m), "rate": m.rate} for m in measures]
        args.json.write_text(json.dumps({"ragnaroq": ragnaroq.__version__, "measures": rows}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
