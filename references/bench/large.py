"""Time RAGnaroq on one folder of many files, and print the times and the size of each file that `index` writes.

    python references/bench/large.py DIR --files 20000 [--json OUT.json]

It makes DIR, which must not be there yet: the Word, Excel, HTML and Markdown files of `make_corpus.py`, 100 to a
folder. The first files of a larger folder are those of a smaller one, so several sizes can be compared. Then it
does what a user does, each step a command line of its own, timed as in `run.py`:

- `first run`: `index` on a folder that was never indexed;
- `nothing to do`: `index` once more;
- `one file edited`: `index` after a line was added to one Markdown file;
- `dry run`, `status` and `search`: the last by keyword, the median of five questions;
- `list_documents` and `search, served`: a server from its start to the answer to its first call.

20,000 files take about 16 GB of disk space. Run it with nothing else running.
"""

import argparse
import json
import os
import platform
import random
import statistics
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from make_corpus import excel_file, html_file, markdown_file, word_file
from run import QUESTIONS, timed

import ragnaroq
from ragnaroq import folder

KINDS = (("docx", word_file), ("xlsx", excel_file), ("html", html_file), ("md", markdown_file))
A_FOLDER = 100
SERVED = """
import json, resource, sys, time
started = time.perf_counter()
import anyio
from mcp import Client
from ragnaroq.serve.mcp import build_server
async def call():
    async with Client(build_server(sys.argv[1])) as client:
        return await client.call_tool(sys.argv[2], json.loads(sys.argv[3]))
assert not anyio.run(call).is_error
print(json.dumps([time.perf_counter() - started, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024]))
"""


def _some(out: Path, numbers: range) -> None:
    for number in numbers:
        suffix, make = KINDS[number % len(KINDS)]
        held = out / f"{number // A_FOLDER:03}"
        held.mkdir(exist_ok=True)
        make(held / f"{number:05}.{suffix}", random.Random(f"mixed {number}"))


def make(out: Path, files: int) -> None:
    out.mkdir(parents=True)
    with ProcessPoolExecutor() as pool:
        parts = [range(start, min(start + A_FOLDER, files)) for start in range(0, files, A_FOLDER)]
        list(pool.map(_some, [out] * len(parts), parts))


def served(root: Path, tool: str, **arguments) -> tuple[float, float]:
    call = [sys.executable, "-c", SERVED, str(root), tool, json.dumps(arguments)]
    return tuple(json.loads(subprocess.run(call, check=True, capture_output=True, text=True).stdout))


def sizes(root: Path) -> dict[str, int]:
    """The bytes of each file that a run writes for the whole folder, and of all that it keeps of the files."""
    state = root / folder.STATE
    found = {
        str(path.relative_to(state)): path.stat().st_size
        for path in (*state.iterdir(), *(state / "index").iterdir())
        if path.is_file()
    }
    kept = sum(path.stat().st_size for path in (state / "files").rglob("*") if path.is_file())
    return {**dict(sorted(found.items(), key=lambda one: -one[1])), "files/": kept}


def measure(root: Path) -> dict[str, tuple[float, float]]:
    """Seconds and peak MiB (of the largest process) of each step."""
    steps: dict[str, tuple[float, float]] = {}

    def step(name: str, *numbers: float) -> None:
        steps[name] = numbers[0], numbers[-1]
        print(f"{name}: {numbers[0]:.2f} s, {numbers[-1]:,.0f} MiB", file=sys.stderr, flush=True)

    index = ["index", str(root), "--quiet"]
    step("first run", *timed(index))
    step("nothing to do", *timed(index))
    with open(root / "000" / "00003.md", "a", encoding="utf8") as handle:
        handle.write("\nThis line is new.\n")
    step("one file edited", *timed(index))
    step("dry run", *timed([*index, "--dry-run"]))
    step("status", *timed(["status", str(root)]))
    runs = [timed(["search", str(root), question, "--retriever", "bm25", "--json"]) for question in QUESTIONS]
    step("search", *(statistics.median(column) for column in zip(*runs, strict=True)))
    step("list_documents", *served(root, "list_documents"))
    step("search, served", *served(root, "search", query=QUESTIONS[0]))
    return steps


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("dir", type=Path)
    parser.add_argument("--files", type=int, default=20_000)
    parser.add_argument("--json", type=Path, help="Write the numbers here too")
    args = parser.parse_args()
    started = time.perf_counter()
    make(args.dir, args.files)
    print(f"made {args.files:,} files in {time.perf_counter() - started:.0f} s", file=sys.stderr, flush=True)
    steps, written = measure(args.dir), sizes(args.dir)
    with open(args.dir / folder.STATE / "chunks.jsonl", "rb") as handle:
        chunks = sum(1 for _ in handle)
    print(
        f"ragnaroq {ragnaroq.__version__}, Python {platform.python_version()}, {os.cpu_count()} CPUs, "
        f"{args.files:,} files, {chunks:,} chunks\n"
    )
    print("| Step | Wall (s) | Peak memory (MiB) |\n| --- | --- | --- |")
    print("\n".join(f"| {name} | {wall:.2f} | {memory:,.0f} |" for name, (wall, memory) in steps.items()))
    print("\n| File in `.ragnaroq/` | MB |\n| --- | --- |")
    print("\n".join(f"| `{name}` | {size / 1e6:,.1f} |" for name, size in written.items()))
    if args.json:
        numbers = {"files": args.files, "chunks": chunks, "steps": steps, "bytes": written}
        args.json.write_text(json.dumps({"ragnaroq": ragnaroq.__version__, **numbers}, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
