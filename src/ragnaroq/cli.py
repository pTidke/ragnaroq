"""Command line: `ragnaroq convert file.pdf --out dir`, and `reference make` / `evaluate` to measure it.

Exit codes: 0 everything accepted by rule; 2 files were written but something needs a
person; 1 the file (for `index`, any file) could not be processed, or, for `index --embed`, the
embedding model is missing or the vector index could not be made, or, for `evaluate`, a file
with an answer key did not score ok; 3 `evaluate` let more critical errors through than allowed.
`evaluate --names` exits 1 when any value on a chunk is wrong or a labelled file was not read, else 0.
`evaluate --layout` exits 0 when the set was scored, whatever the scores are, and 1 when it could not be.
`search` exits 1 when the folder is not indexed, the query, `--k`, a filter or the retriever is not
valid, or vector or hybrid, asked for, cannot run (no vector index of the embedding model, or the model is
missing), else 0, with or without hits (a closed pipe changes no exit code). `serve` exits 1 when the folder
is not indexed or ragnaroq[serve] is not installed, else 0 when the host closes the connection; Ctrl-C ends
it at once, as SIGINT does (130 in a shell).
"""

import argparse
import contextlib
import ctypes
import json
import math
import os
import re
import signal
import sys
from collections import Counter
from dataclasses import asdict, replace
from pathlib import Path

from . import __version__, evaluate, folder, reference, review, status
from .chunkeval import RETRIEVERS as SCORED_RETRIEVERS
from .config import Config, NamesSettings
from .jobs import MEMORY_A_JOB, MOST, says_parallel
from .model import Document
from .ocr import EngineUnavailable, available
from .ocr.easyocr import EasyOcr
from .pipeline import ConversionError, convert, name_outputs, write
from .policy import needs_review
from .readers import ReaderRefused, ReaderUnavailable, read_as_pdf
from .reference import PROFILES
from .semantic.overrides import Override
from .semantic.rules import MAX_CHARS_LIMITS, STRATEGIES
from .serve import FolderNotIndexed, parse_filters
from .serve.embed import CANDIDATES as EMBED_MODELS
from .serve.embed import DEFAULT as EMBED_DEFAULT
from .serve.embed import LocalEmbedder
from .serve.filters import KEYS
from .serve.index import update_index
from .serve.search import HYBRID_DEFAULT, MAX_K, RETRIEVERS, search

_SHOWN_CHARS = 300  # the characters of a hit's text that `search` prints without --json
_SHOWN_PLACES = 3  # how many of the other places of a hit's text it names then


def _chunk_chars(text: str) -> int:
    """`--chunk-chars`: a whole number in the range ragnaroq.toml allows for max_chars."""
    low, high = MAX_CHARS_LIMITS
    value = int(text) if text.isascii() and text.isdigit() else None
    if value is None or not low <= value <= high:
        raise argparse.ArgumentTypeError(f"must be a whole number from {low} to {high}")
    return value


def _place(text: str) -> str:
    """`--state-dir`: a folder. An empty one, as of a shell variable that is not set, would be the current folder."""
    if not text:
        raise argparse.ArgumentTypeError("must not be empty")
    return text


def _pattern(text: str) -> str:
    """`--exclude`: a pattern. A name that is not UTF-8 is never read, so no pattern is needed for one."""
    if not text:
        raise argparse.ArgumentTypeError("must not be empty")
    try:
        text.encode("utf8")
    except UnicodeEncodeError:
        raise argparse.ArgumentTypeError("must be UTF-8 text") from None
    return text


def _jobs(text: str) -> int:
    """`--jobs`: a whole number, 0 for one a processor."""
    if not (text.isascii() and text.isdigit()):
        raise argparse.ArgumentTypeError("must be a whole number, 0 or more")
    return int(text)


def _seconds(text: str) -> float:
    """`--semantic-seconds`: a finite number of seconds greater than 0 (what NamesSettings accepts)."""
    try:
        value = float(text)
    except ValueError:
        value = math.nan
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError("must be a number of seconds greater than 0")
    return value


def _budget(text: str) -> float:
    """`--semantic-budget`: a finite number of seconds, 0 or more (0 spends the budget at once)."""
    try:
        value = float(text)
    except ValueError:
        value = math.nan
    if not math.isfinite(value) or value < 0:
        raise argparse.ArgumentTypeError("must be a number of seconds, 0 or more")
    return value


def _one_heap() -> None:
    """Let the threads of this command share one heap, as one thread would use it. glibc gives each its own, and
    much of what is freed in one stays there: four jobs kept some 900 MB of pages that were long done, and in
    one heap less than half. Where there is no glibc nothing happens, and a setting of the user's own stays.

    It is not for a command that reads with a model in this process. The threads that a model computes with ask
    for memory all the time: in one heap they wait for each other, and EasyOCR takes a third longer for a page."""
    if "MALLOC_ARENA_MAX" in os.environ or "arena_max" in os.environ.get("GLIBC_TUNABLES", ""):
        return
    with contextlib.suppress(AttributeError, OSError, TypeError):
        ctypes.CDLL(None).mallopt(-8, 1)  # M_ARENA_MAX


def main(argv: list[str] | None = None) -> int:
    for name, mode in (("stdin", "r"), ("stdout", "w"), ("stderr", "w")):
        if getattr(sys, name) is None:  # closed from the start, as by `>&-`: in this order each gets its own
            setattr(sys, name, open(os.devnull, mode))  # noqa: SIM115 - descriptor, which a file would take
    parser = argparse.ArgumentParser(prog="ragnaroq", description=__doc__.splitlines()[0])
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser(
        "convert", help="Convert a file into document.json, document.md, chunks.jsonl and metadata.json"
    )
    run.add_argument("pdf", metavar="FILE")
    run.add_argument("--out", required=True)
    run.add_argument(
        "--strategy",
        choices=STRATEGIES,
        default=None,
        help="Cut the chunks with this strategy instead of the one the rules choose",
    )
    run.add_argument("--ocr", choices=["auto", "none"], default="auto")
    run.add_argument("--lang", default="eng", help="OCR languages joined by +, for example eng+hin")
    run.add_argument("--dpi", type=int, default=200)
    run.add_argument("--exclude-script", action="append", default=[], help="For example Deva")
    run.add_argument(
        "--no-isolation",
        action="store_true",
        help="Read pages in this process: quicker to start, with no time or memory limit",
    )
    idx = sub.add_parser(
        "index", help="Make a folder ready for retrieval: .ragnaroq/ holds chunks.jsonl, a manifest, changes"
    )
    idx.add_argument("folder")
    idx.add_argument("--fresh", action="store_true", help="Read every file again")
    idx.add_argument(
        "--dry-run",
        action="store_true",
        help="Only say which files the run would read, or judge or cut again from their last reading, and why. It "
        "writes nothing and fetches no model",
    )
    told = idx.add_mutually_exclusive_group()
    told.add_argument("--quiet", action="store_true", help="Say on stderr only what went wrong")
    told.add_argument(
        "--verbose",
        action="store_true",
        help="Say of each file what was done with it, why, and how many seconds that took",
    )
    idx.add_argument("--ocr", choices=["auto", "none"], default="auto")
    idx.add_argument("--lang", default="eng", help="OCR languages joined by +, for example eng+hin")
    idx.add_argument("--dpi", type=int, default=200)
    idx.add_argument("--exclude-script", action="append", default=[], help="For example Deva")
    idx.add_argument(
        "--exclude",
        action="append",
        type=_pattern,
        default=[],
        metavar="GLOB",
        help='Leave out the files whose path from the root of the folder matches, such as "*.tmp", or all of a '
        'folder, such as "drafts/". Repeat it for several; those of exclude in ragnaroq.toml are left out too',
    )
    for command in (run, idx):
        command.add_argument(
            "--file-timeout",
            type=float,
            help="Seconds a file that is not a PDF may take to read (default 120)",
        )
    idx.add_argument(
        "--max-cells",
        type=int,
        help="Most cells or lines read from one file that is not a PDF; the rest is cut and flagged "
        "(default 200000)",
    )
    idx.add_argument(
        "--embed",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Then bring the vector index in .ragnaroq/index/ up to date: a local embedding model "
        "(ragnaroq[embed]) embeds only the chunk texts it has not embedded before",
    )
    state = sub.add_parser(
        "status",
        help="Say how the files of an indexed folder are, why some need a person, and what its search indexes "
        "cover",
    )
    state.add_argument("folder")
    state.add_argument("--json", action="store_true", help="Print one JSON object")
    asks = sub.add_parser(
        "review",
        help="List what a person still has to look at in an indexed folder, as text for ragnaroq-review.toml, "
        "where the decisions are kept",
    )
    asks.add_argument("folder")
    asks.add_argument(
        "files",
        nargs="*",
        metavar="GLOB",
        help='Only the files whose path from the root of the folder matches, such as "contracts/*"',
    )
    asks.add_argument("--json", action="store_true", help="Print one JSON object")
    seek = sub.add_parser(
        "search",
        help="Search the chunks of an indexed folder by keyword (BM25), and by the vectors of their meaning "
        "where the folder has a vector index",
    )
    seek.add_argument("folder")
    seek.add_argument("query")
    seek.add_argument(
        "--k", type=int, default=10, help=f"How many chunks to return, 1 to {MAX_K} (default 10)"
    )
    seek.add_argument(
        "--filter",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help=f"Search only the chunks whose metadata match; the keys are {', '.join(KEYS)}. Repeat a key "
        "for any of its values. status is accepted, flagged, blocked or all (default accepted and flagged); "
        "path an exact path, a prefix ending in /, or a glob; references as section 80C or notification "
        "1/2026, however the document writes them, and terms as the documents define them, both matched "
        "without regard to case; dates YYYY-MM-DD",
    )
    auto = (
        "auto is hybrid where the folder has a vector index of the embedding model and the model runs, "
        "else bm25"
        if HYBRID_DEFAULT
        else "auto is bm25"
    )
    seek.add_argument(
        "--retriever",
        choices=RETRIEVERS,
        default="auto",
        help=f"{auto}; vector and hybrid need ragnaroq[embed] and a vector index "
        "(ragnaroq index FOLDER --embed)",
    )
    seek.add_argument(
        "--json", action="store_true", help="Print one JSON object, with each chunk's whole text"
    )
    seek.add_argument(
        "--all-copies",
        action="store_true",
        help="Give a text that stands in several places, as in copies of a file, as a hit for each of them. By "
        "default it is one hit, which names the other places",
    )
    serving = sub.add_parser(
        "serve", help="Serve an indexed folder, read-only, to a local MCP host over stdio (ragnaroq[serve])"
    )
    serving.add_argument("folder")
    for command in (idx, state, asks, seek, serving):
        command.add_argument(
            "--state-dir",
            type=_place,
            metavar="DIR",
            help="Keep the index in DIR, a folder of its own outside FOLDER, instead of in FOLDER/.ragnaroq: for a "
            "folder that cannot be written to. Give it to status, review, search and serve too"
            if command is idx
            else "The folder that holds the index, when index was given one (--state-dir)",
        )
    schema = sub.add_parser("schema", help="Print the JSON schema of document.json")
    schema.add_argument("--metadata", action="store_true", help="Print the schema of metadata.json instead")
    listing = sub.add_parser("engines", help="List the OCR engines that can run here")
    ref = sub.add_parser("reference", help="Make reference PDFs whose correct text is known")
    ref_sub = ref.add_subparsers(dest="action", required=True)
    make = ref_sub.add_parser(
        "make", help="Turn born-digital PDFs into scan-like PDFs, each with a truth file of every word"
    )
    make.add_argument("pdf", nargs="+")
    make.add_argument("--out", required=True)
    make.add_argument(
        "--profile",
        action="append",
        choices=sorted(PROFILES),
        help="How to roughen the pages; repeat for several (default: all)",
    )
    make.add_argument("--pages", help='Pages of each PDF to use, for example "1-3,7" (default: all)')
    check = sub.add_parser("evaluate", help="Run the engine on references and measure how often it is wrong")
    check.add_argument(
        "folder",
        metavar="FOLDER",
        nargs="?",
        help="Folder of references: *.pdf with *.truth.json beside each. Needed unless --layout is given",
    )
    check.add_argument("--out", required=True, help="Where evaluation.md and evaluation.json go")
    check.add_argument(
        "--chunking",
        metavar="QUESTIONS",
        help="A JSON Lines file of questions: compare 0.3's chunker with the current one instead",
    )
    check.add_argument(
        "--retriever",
        action="append",
        choices=SCORED_RETRIEVERS,
        help="With --chunking: rank the chunks by bm25 (the default), vector or hybrid; repeat for several. "
        "vector and hybrid rank the current chunker's chunks only, and need ragnaroq[embed]",
    )
    check.add_argument(
        "--names",
        metavar="LABELS",
        help="A JSON Lines file of hand-written labels (a path with issuer and parties as entities with "
        "ids): score the issuer and parties on the chunks with the names model, instead",
    )
    check.add_argument(
        "--layout",
        metavar="SET",
        help="A folder of PDFs with labels.jsonl, the lines of each page in the order a person reads them: "
        "score the order of the lines, the headings, false tables and running headers left in the text, with "
        "no OCR, instead",
    )
    check.add_argument("--lang", default="eng")
    check.add_argument("--dpi", type=int, default=200)
    check.add_argument("--exclude-script", action="append", default=[])
    check.add_argument(
        "--min-similarity", type=float, help="Agreement threshold to evaluate (default: the policy's)"
    )
    check.add_argument("--same-letters", action="store_true", help="Evaluate the strict agreement rule")
    check.add_argument(
        "--fresh", action="store_true", help="Read every reference again instead of reusing <out>/cache"
    )
    check.add_argument(
        "--max-critical-false-accepts",
        type=float,
        help="Exit 3 when the share of accepted lines wrong on a critical token is above this, e.g. 0.001",
    )

    def switch(command) -> dict:
        """An option that is on or off. For `index` the folder's `ragnaroq.toml` may switch it on, so there is a
        --no- to switch it off."""
        if command is idx:
            return {"action": argparse.BooleanOptionalAction, "default": False}
        return {"action": "store_true"}

    for command in (run, check, idx):
        command.add_argument(
            "--jobs",
            type=_jobs,
            default=0,
            metavar="N",
            help="How many pages of a PDF, and files of a folder, to read at once (default: one for each processor "
            f"and each {MEMORY_A_JOB // 1024**2} MB of memory, up to {MOST}). The result is the same. Each may use "
            f"up to {f'{Config().page_memory_mb:,} MB' if command is check else '--page-memory-mb'}",
        )
        command.add_argument(
            "--keep-furniture",
            action="store_true",
            help="Keep a PDF's running headers, footers and page numbers in its chunks (document.json has them "
            "either way)",
        )
        command.add_argument(
            "--third-reader",
            action="store_true",
            help="Let a vision-language model settle lines the two readers disagree on",
        )
        command.add_argument("--vlm-models", help="Folder with the third reader's model files")
        command.add_argument(
            "--vlm-download",
            action="store_true",
            help="Fetch missing model files into --vlm-models, or the Hugging Face cache when that is "
            "not given",
        )
        command.add_argument(
            "--third-reader-budget", type=float, help="Seconds the third reader may spend on each document"
        )
        command.add_argument(
            "--semantic",
            **switch(command),
            help="Let a small local model name each document's issuer and parties; only names the text "
            "gives, on accepted lines, reach the chunks",
        )
        command.add_argument("--semantic-models", help="Folder with the names model's files")
        command.add_argument(
            "--semantic-download",
            action="store_true",
            help="Fetch missing model files into --semantic-models, or the Hugging Face cache when that "
            "is not given",
        )
        command.add_argument(
            "--semantic-seconds",
            type=_seconds,
            metavar="SECONDS",
            help=f"Seconds the names model may spend on one document (default {NamesSettings().seconds:g})",
        )
        command.add_argument(
            "--semantic-budget",
            type=_budget,
            metavar="SECONDS",
            help="Seconds the names model may spend in one run; documents not reached are flagged",
        )
    for command in (run, idx):
        command.add_argument(
            "--chunk-chars",
            type=_chunk_chars,
            default=1200,
            help="Longest chunk, 200 to 4000 (default 1200)",
        )
        command.add_argument(
            "--trust-native",
            **switch(command),
            help="Accept the clean text-layer lines that no OCR has read: with no engine installed, with --ocr none, "
            "and on a page that the engine could not read. An engine that is installed still checks every page, so "
            "this saves no time",
        )
        command.add_argument(
            "--same-letters",
            action="store_true",
            help="Strict: two readings must have the same letters and digits, not only be similar",
        )
        command.add_argument(
            "--page-timeout", type=float, help="Seconds a PDF page may take to read (default 60)"
        )
        command.add_argument(
            "--ocr-timeout",
            type=_seconds,
            metavar="SECONDS",
            help=f"Seconds Tesseract may take for one page or image (default {Config().ocr_timeout_seconds:g})",
        )
        command.add_argument(
            "--page-memory-mb",
            type=int,
            help="Memory the page reader (for index, also the file reader) may use (default 2048)",
        )
        command.add_argument(
            "--describe-images",
            action="store_true",
            help="Let a small model write one sentence for each image, kept as a label (model)",
        )
        command.add_argument("--describe-models", help="Folder with the image describer's model files")
        command.add_argument(
            "--describe-download",
            action="store_true",
            help="Fetch missing model files into --describe-models, or the Hugging Face cache when "
            "that is not given",
        )
    for command in (idx, seek, serving, check):
        command.add_argument("--embed-models", help="Folder with the embedding model's files")
    for command in (idx, seek, check):  # the server never downloads
        command.add_argument(
            "--embed-download",
            action="store_true",
            help="Fetch missing model files into --embed-models, or the Hugging Face cache when that is "
            "not given",
        )
    check.add_argument(
        "--embed-model",
        choices=sorted(EMBED_MODELS),
        default=EMBED_DEFAULT,
        help="With --chunking: the embedding model of the vector and hybrid retrievers "
        f"(default {EMBED_DEFAULT})",
    )
    for command in (idx, seek, serving):  # each model has a vector index of its own
        command.add_argument(
            "--embed-model",
            choices=sorted(EMBED_MODELS),
            help=f"The embedding model whose vector index is kept and searched (default {EMBED_DEFAULT})",
        )
    for command in (run, listing, check, idx):
        command.add_argument("--easyocr-models", help="Folder with EasyOCR's model files (the second reader)")
        command.add_argument(
            "--easyocr-download",
            action="store_true",
            help="Fetch missing EasyOCR model files into --easyocr-models",
        )
    args = parser.parse_args(argv)
    table = {}
    if args.command == "index" and folder.supported():
        try:
            table = folder.options(args.folder)
        except (folder.FolderError, OSError) as error:
            print(json.dumps({"error": str(error)}), file=sys.stderr)
            return 1
        idx.set_defaults(**{name.replace("-", "_"): value for name, value in table.items()})
        args = parser.parse_args(argv)  # again: what the command line gives wins
    if args.command == "evaluate":
        if (args.folder is None) == (args.layout is None):
            check.error("give one of the two: FOLDER or --layout SET")
        for option, given in (("--names", args.names), ("--chunking", args.chunking)):
            if args.layout is not None and given:
                check.error(f"--layout scores a set of its own: leave {option} out")
    dry = args.command == "index" and args.dry_run

    def engines_here(config=None):
        config = config or Config()
        found = available(
            config.languages,
            easyocr_models=args.easyocr_models,
            easyocr_download=args.easyocr_download and not dry,
            timeout=config.ocr_timeout_seconds,
        )
        if dry and args.easyocr_download and not any(engine.name == EasyOcr.name for engine in found):
            engine = EasyOcr(args.easyocr_models)
            with contextlib.suppress(EngineUnavailable):  # else the run fetches its models and reads with it
                engine.version()
                found.append(engine)
        return found

    def readers(config):
        """The OCR engines for a command that reads, which is about to begin."""
        engines = engines_here(config) if getattr(args, "ocr", "auto") == "auto" else []
        if all(map(says_parallel, [*engines, *filter(None, [third_reader, describer])])):
            _one_heap()
        return engines

    if args.command == "schema":
        if args.metadata:
            from .semantic.model import DocumentMetadata

            _print(json.dumps(DocumentMetadata.model_json_schema(), indent=2))
        else:
            _print(json.dumps(Document.model_json_schema(), indent=2))
        return 0
    if args.command == "engines":
        for engine in engines_here():
            _print(f"{engine.name} {engine.version()}")
        return 0
    if args.command == "reference":
        made = []
        for pdf in args.pdf:
            for profile in args.profile or sorted(PROFILES):
                try:
                    chosen = reference.page_numbers(args.pages) if args.pages else None
                    pdf_path, truth_path = reference.make(pdf, profile, args.out, pages=chosen)
                except (ValueError, OSError, MemoryError) as error:
                    full = isinstance(error, MemoryError)
                    why = "Reading the file ran out of memory." if full else str(error)
                    print(json.dumps({"error": why, "pdf": pdf, "profile": profile}), file=sys.stderr)
                    return 1
                made.append({"pdf": str(pdf_path), "truth": str(truth_path)})
        _print(json.dumps({"references": made}))
        return 0
    if args.command == "status":
        return _status(args)
    if args.command == "review":
        return _review(args)
    if args.command == "search":
        return _search(args)
    if args.command == "serve":
        return _serve(args)
    if args.command == "index" and not folder.supported():
        # Said before any model is checked: a check may import torch and download a model for nothing.
        print(json.dumps({"error": folder.UNSUPPORTED}), file=sys.stderr)
        return 1

    def ready(check, libraries, fetches: bool) -> bool:
        """Whether a model can run, asked before any file is read; when it cannot, the reason is printed. A dry
        run fetches nothing, so where the run would fetch the files it asks only for the libraries."""
        try:
            libraries() if dry and fetches else check()
        except (EngineUnavailable, OSError) as error:
            print(json.dumps({"error": str(error)}), file=sys.stderr)
            return False
        return True

    third_reader = None
    if args.command in ("convert", "evaluate", "index") and args.third_reader:
        from .ocr.paddle_vl import PaddleOcrVl

        third_reader = PaddleOcrVl(model_dir=args.vlm_models, download=args.vlm_download)
        prepared = third_reader.check if dry else third_reader.prepare
        if not ready(prepared, third_reader.version, args.vlm_download):
            return 1

    namer = None
    if (args.command in ("convert", "index") and args.semantic) or (
        args.command == "evaluate" and args.names
    ):
        from .semantic.namer import LocalNamer

        namer = LocalNamer(model_dir=args.semantic_models, download=args.semantic_download)
        if not ready(namer.check, namer.version, args.semantic_download):
            return 1
    elif args.command == "evaluate" and args.semantic and not args.names:
        _say("--semantic has no effect on evaluate.")

    describer = None
    if args.command == "index" and args.describe_images:
        from .ocr.describe import SmolVlm

        describer = SmolVlm(model_dir=args.describe_models, download=args.describe_download)
        if not ready(describer.check, describer.version, args.describe_download):
            return 1
    elif args.command == "convert" and args.describe_images:
        # A PDF has no figures in this version, so there is nothing to describe, and no model to load.
        _say("--describe-images has no effect on a PDF: its pages have no figures yet.")

    embedder = None
    if args.command == "index" and args.embed:
        embedder = LocalEmbedder(
            model_dir=args.embed_models, download=args.embed_download, pin=args.embed_model or EMBED_DEFAULT
        )
        if not ready(embedder.check, lambda: embedder._libraries(), args.embed_download):
            return 1
    elif args.command == "index" and (
        args.embed_model != table.get("embed-model") or args.embed_models or args.embed_download
    ):
        _say("--embed-model, --embed-models and --embed-download have no effect without --embed.")

    def with_budget(config):
        if args.third_reader_budget is None:
            return config
        settings = replace(config.third_reader, budget_seconds=args.third_reader_budget)
        return replace(config, third_reader=settings)

    if args.command == "evaluate":
        config = Config(
            dpi=args.dpi,
            languages=tuple(args.lang.split("+")),
            exclude_scripts=tuple(args.exclude_script),
            jobs=args.jobs,
            drop_furniture=not args.keep_furniture,
        )
        if args.min_similarity is not None:
            config = replace(config, policy=replace(config.policy, min_similarity=args.min_similarity))
        if args.same_letters:
            config = replace(config, policy=replace(config.policy, same_letters=True))
        config = _names_limits(args, with_budget(config))
        if args.layout is not None:
            return _layout(args, config)
        if args.names:
            return _names(args, config, namer)
        if args.chunking:
            return _chunking(args, config)
        try:
            report = evaluate.run(
                args.folder,
                config=config,
                engines=readers(config),
                progress=lambda done, total, name: _say(f"[{done}/{total}] {name}"),
                cache=None if args.fresh else Path(args.out) / "cache",
                third_reader=third_reader,
            )
        except (ConversionError, EngineUnavailable, OSError, ValueError) as error:
            print(json.dumps({"error": str(error)}), file=sys.stderr)
            return 1
        files = evaluate.write(report, args.out)
        rates = report.total.rates()
        printed = {"total": rates, "files": {k: str(v) for k, v in files.items()}}
        failed = [f.name for f in report.exact.files if not f.ok] if report.exact else []
        if report.exact:
            printed["exact"] = {
                "files": len(report.exact.files),
                "ok": len(report.exact.files) - len(failed),
                "failed": failed,
            }
        _print(json.dumps(printed))
        limit = args.max_critical_false_accepts
        too_high = limit is not None and (rates["critical_false_accept_rate"] or 0) > limit
        return 3 if too_high else 1 if failed else 0
    if args.command == "index":
        return _index(args, with_budget, readers, third_reader, describer, namer, embedder)
    config = _output_options(
        args,
        Config(
            dpi=args.dpi,
            languages=tuple(args.lang.split("+")),
            exclude_scripts=tuple(args.exclude_script),
        ),
    )
    if args.no_isolation:
        config = replace(config, isolate_pages=False)
    config = with_budget(config)
    name = Path(args.pdf).name
    try:
        data = Path(args.pdf).read_bytes()
        engines = readers(config) if read_as_pdf(name, data) else []  # none is looked for in vain
        document = convert(data, config=config, engines=engines, filename=name, third_reader=third_reader)
    except (ConversionError, EngineUnavailable, ReaderRefused, ReaderUnavailable, OSError) as error:
        print(json.dumps({"error": getattr(error, "message", None) or str(error)}), file=sys.stderr)
        return 1
    except MemoryError:
        print(json.dumps({"error": "Reading the file ran out of memory."}), file=sys.stderr)
        return 1
    override = (
        Override(pattern=f"--strategy {args.strategy}", strategy=args.strategy) if args.strategy else None
    )
    try:
        files = write(document, args.out, config, override=override)
    except OSError as error:
        print(
            json.dumps({"error": f"{args.out} cannot be written ({error.strerror or error})."}),
            file=sys.stderr,
        )
        return 1
    if namer is not None:
        try:
            name_outputs(Path(args.out), document, namer, config)
        except (OSError, ValueError) as error:
            what = (error.strerror or error) if isinstance(error, OSError) else error
            print(json.dumps({"error": f"The names could not be written ({what})."}), file=sys.stderr)
            return 1
        _failed_names_note(Path(args.out))
    _print(json.dumps({"summary": document.summary, "files": {k: str(v) for k, v in files.items()}}))
    return 2 if needs_review(document) else 0


def _output_options(args, config: Config) -> Config:
    """The options convert and index share: chunk size, how much is read at once, whether headers stay in the
    chunks, the two policy switches, and the page limits."""
    config = replace(
        config, chunk_chars=args.chunk_chars, jobs=args.jobs, drop_furniture=not args.keep_furniture
    )
    if args.trust_native:
        config = replace(config, policy=replace(config.policy, accept_native_without_crosscheck=True))
    if args.same_letters:
        config = replace(config, policy=replace(config.policy, same_letters=True))
    if args.page_timeout is not None:
        config = replace(config, page_timeout_seconds=args.page_timeout)
    if args.page_memory_mb is not None:
        config = replace(config, page_memory_mb=args.page_memory_mb)
    if args.file_timeout is not None:
        config = replace(config, file_timeout_seconds=args.file_timeout)
    if args.ocr_timeout is not None:
        config = replace(config, ocr_timeout_seconds=args.ocr_timeout)
    return _names_limits(args, config)


def _names_limits(args, config: Config) -> Config:
    """`--semantic-seconds` and `--semantic-budget` as the config's names settings (they change neither what
    is read nor how a file is cut, so no key moves)."""
    if args.semantic_seconds is None and args.semantic_budget is None:
        return config
    settings = NamesSettings(
        seconds=config.names.seconds if args.semantic_seconds is None else args.semantic_seconds,
        budget_seconds=config.names.budget_seconds if args.semantic_budget is None else args.semantic_budget,
    )
    return replace(config, names=settings)


def _failed_names_note(out: Path) -> None:
    """One line on stderr when the model gave no answer for the document (a timeout, a failure or a spent
    budget; the flag is in metadata.json). Best effort: it never changes an exit code."""
    try:
        flags = json.loads((out / "metadata.json").read_text(encoding="utf8"))["flags"]
        failed = {f["rule"] for f in flags} & {"names.timeout", "names.failed", "names.budget"}
        if failed:
            _say(f"The document could not be read by the names model ({', '.join(sorted(failed))}).")
    except (OSError, ValueError, KeyError, TypeError):
        pass


def _plain(text: str) -> str:
    """A name that is safe to print: control characters (C0, C1 and DEL) written as \\xNN, and so is a byte of
    a name that is not UTF-8, which Python holds as a surrogate."""
    text = re.sub(r"[\udc80-\udcff]", lambda found: f"\\x{ord(found.group()) - 0xDC00:02x}", text)
    return re.sub(r"[\x00-\x1f\x7f-\x9f]", lambda found: f"\\x{ord(found.group()):02x}", text)


def _print(text: str) -> None:
    """Print on stdout what a command has to give."""
    with _may_close(sys.stdout):
        print(text)


def _say(line: str) -> None:
    """Print a line on stderr. A stderr that is closed, or on a full disk, stops nothing."""
    with contextlib.suppress(OSError), _may_close(sys.stderr):
        print(_plain(line), file=sys.stderr)


def _index(args, with_budget, readers, third_reader, describer=None, namer=None, embedder=None) -> int:
    config = Config(
        dpi=args.dpi,
        languages=tuple(args.lang.split("+")),
        exclude_scripts=tuple(args.exclude_script),
        exclude=tuple(args.exclude),
    )
    config = _output_options(args, config)
    if args.max_cells is not None:
        config = replace(config, max_cells=args.max_cells)
    config = with_budget(config)
    try:
        reading = {
            "engines": readers(config),
            "third_reader": third_reader,
            "describer": describer,
            "namer": namer,
            "fresh": args.fresh,
        }
        if args.dry_run:
            return _planned(folder.plan(args.folder, config, state_dir=args.state_dir, **reading), args)
        report = folder.index(
            args.folder,
            config,
            **reading,
            state_dir=args.state_dir,
            each=lambda entry, step: _file_done(entry, step, args),
            notice=_say,
        )
    except (folder.FolderError, EngineUnavailable, OSError) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return 1
    except MemoryError:
        print(
            json.dumps({"error": "No memory was left, so the run stopped before its end."}), file=sys.stderr
        )
        return 1
    update, failure = None, None
    if embedder is not None:  # the chunks are written: their vectors now
        try:
            said = None if args.quiet else _say
            update = update_index(Path(args.folder), embedder, progress=said, state_dir=args.state_dir)
        except (folder.FolderError, FolderNotIndexed, EngineUnavailable, OSError, ValueError) as error:
            failure = str(error)
    changed = report.changes.chunks_added or report.changes.chunks_changed
    behind = _vector_indexes_behind(args.folder, args.state_dir) if embedder is None and changed else []
    # The same hint for many files is said once.
    hints = {e.error.rsplit(": ", 1)[-1] for e in report.manifest.files if e.rule == "reader.unavailable"}
    for note in report.notes:
        _say(note)
    for hint in sorted(hints):
        _say(f"Some files were not read, because a library is missing: {hint}")
    for line in behind:
        _say(line)
    if failure is not None:
        _say(json.dumps({"error": failure}))
    if update is not None and not args.quiet:
        _say(
            f"embedded {update.embedded:,}, reused {update.reused:,}, dropped {update.dropped:,} "
            f"in {update.seconds:.1f} s"
        )
    if not args.quiet:
        for line in _run_lines(report, args.folder, args.state_dir):
            _say(line)
    with contextlib.suppress(OSError):  # the work is done, whoever reads of it
        _summary(report, folder.state_of(args.folder, args.state_dir), update)
    return 1 if report.failed or failure is not None else 2 if report.needs_review else 0


@contextlib.contextmanager
def _may_close(stream):
    """Print here on `stream` what a reader may stop reading early (`| head`): that changes no exit code, and
    what is left goes nowhere."""
    try:
        yield
        stream.flush()  # here, so a closed pipe is met here and not at exit
    except BrokenPipeError:
        with contextlib.suppress(AttributeError, OSError):  # a notebook's stream has no descriptor
            os.dup2(os.open(os.devnull, os.O_WRONLY), stream.fileno())


def _status(args) -> int:
    try:
        found = status.look(args.folder, args.state_dir)
    except (FolderNotIndexed, OSError) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return 1
    if args.json:
        _print(json.dumps(found.model_dump()))
    else:
        _print("\n".join(map(_plain, status.lines(found))))
    return 0


def _review(args) -> int:
    try:
        found = review.look(args.folder, args.state_dir, args.files)
    except (FolderNotIndexed, folder.FolderError, OSError) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return 1
    for note in found.notes:
        _say(note)
    with _may_close(sys.stdout):
        print(json.dumps(found.model_dump()) + "\n" if args.json else review.as_toml(found), end="")
    return 0


# What was done with a file, by `Step.action`, in the order in which a run counts them.
_DID = {
    **{"read": "read", "judged": "judged again", "cut": "cut again"},
    **{"moved": "moved", "copied": "copied", "reused": "reused"},
}


def _file_done(entry, step, args) -> None:
    """Say of a file that is done its status and path, why it failed, and with --verbose what was done with it.
    With --quiet only a file that failed is named, or a file or folder that could not be opened."""
    unopened = entry.skipped.startswith("unreadable")
    if args.quiet and entry.status != "failed" and not unopened:
        return
    line = f"{entry.status:8} {entry.path}"
    if args.verbose:
        said = step.why or step.action
        if step.source:
            said = f"{_DID[step.action]} from {step.source} in {step.seconds:.1f} s"
        elif step.action not in ("reused", "skipped"):
            said = f"{_DID[step.action]} in {step.seconds:.1f} s: {step.why}"
        if step.unchecked_pages:
            said += f"; {_pages(step.unchecked_pages)} not cross-checked"
        line += f" ({said})"
    elif unopened:
        line += f" ({entry.skipped})"
    if entry.status == "failed" and entry.rule != "reader.unavailable":  # said once for all, at the end
        line += f": {entry.error}"
    _say(line)


def _pages(count: int) -> str:
    return f"{count:,} page{'' if count == 1 else 's'}"


def _files(count: int) -> str:
    return f"{count:,} file{'' if count == 1 else 's'}"


def _skipped(steps) -> str:
    """How many files are skipped, by reason: "3 skipped (2 hidden, 1 empty)"."""
    why = Counter(step.why for step in steps if step.action == "skipped")
    reasons = ", ".join(f"{count:,} {reason}" for reason, count in why.most_common())
    return f"{why.total():,} skipped ({reasons})"


def _run_lines(report, root, state_dir=None) -> list[str]:
    """What a run did, in a few lines."""
    did = Counter(step.action for step in report.steps)
    parts = [f"{did[action]:,} {said}" for action, said in _DID.items() if did[action]]
    if did["skipped"]:
        parts.append(_skipped(report.steps))
    lines = [
        f"{_files(len(report.steps))} in {report.seconds:.1f} s: {', '.join(parts) or 'nothing to read'}."
    ]
    states = Counter(entry.status for entry in report.manifest.files)
    parts = [f"{states['failed']:,} failed"] if states["failed"] else []
    if review := states["review"]:
        parts.append(f"{review:,} need{'s' if review == 1 else ''} review")
    if parts:
        lines.append(f"{' and '.join(parts)}: {status.status_command(root, state_dir)} says why.")
    if unchecked := sum(step.unchecked_pages for step in report.steps):
        verb, them = ("was", "it") if unchecked == 1 else ("were", "them")
        lines.append(f"{_pages(unchecked)} read {verb} not cross-checked: no second reader read {them}.")
    return lines


def _planned(plan, args) -> int:
    """Say what a run would do (`--dry-run`): a line on stderr for each file that would be read, judged again, cut
    again, moved, copied or removed, then how many there are, as JSON on stdout too."""
    did = Counter(step.action for step in plan.steps)
    work = [step for step in plan.steps if step.action not in ("reused", "skipped")]
    why = Counter(step.why for step in work)
    lines = [*plan.changed_settings, *plan.notes]
    moved = {step.source for step in work if step.action == "moved"}
    removed = [path for path in plan.removed if path not in moved]
    if not args.quiet:
        for step in plan.steps if args.verbose else work:
            said = f"from {step.source}" if step.source else step.why
            lines.append(f"{step.action:8} {step.path}{f' ({said})' if said else ''}")
        lines += [f"{'remove':8} {path}" for path in removed]
        parts = [f"{did[action]:,} would be {said}" for action, said in _DID.items() if did[action]]
        if did["skipped"]:
            parts.append(_skipped(plan.steps))
        if removed:
            parts.append(f"the chunks of {_files(len(removed))} would be removed")
        lines.append(
            f"{_files(len(plan.steps))}: {', '.join(parts) or 'nothing to do'}. Nothing was written."
        )
        later = [flag for flag, given in (("--semantic", args.semantic), ("--embed", args.embed)) if given]
        if later:
            lines.append(f"What {' and '.join(later)} would do afterwards is not in this plan.")
    counts = {action: did[action] for action in (*_DID, "skipped")}
    for line in lines:
        _say(line)
    with contextlib.suppress(OSError):
        _print(json.dumps({"dry_run": {**counts, "removed": len(plan.removed)}, "why": dict(why)}))
    return 0


def _vector_indexes_behind(root: str, state_dir: str | None) -> list[str]:
    """A line for each vector index in the folder, after an index run without --embed that added or changed
    chunks: they rank by BM25 only until the index is brought up to date, and the line says how."""
    from .serve.embed import candidate_keys
    from .serve.folder import index_command
    from .serve.index import INDEX

    names, indexes = candidate_keys(), folder.state_of(root, state_dir) / INDEX
    try:
        keys = sorted(path.name for path in indexes.iterdir() if (path / "index.json").is_file())
    except OSError:
        return []
    lines = []
    for key in keys:
        name = names.get(key)
        where = (
            f"in {state_dir or folder.STATE}/{INDEX}/ was not brought up to date: new and changed chunks rank by "
            "BM25 only"
        )
        if name is None:
            lines.append(f"the vector index {key} {where} until it is updated")
        else:
            flags = ["--embed-model", name] if name != EMBED_DEFAULT else []
            lines.append(
                f"the vector index of {name} {where} until: "
                f"{index_command(root, '--embed', *flags, state_dir=state_dir)}"
            )
    return lines


def _summary(report, out: Path, update=None) -> None:
    """One JSON line: the files by status, the changes, where they are, and with --embed what the update of
    the vector index did."""
    changes = report.changes
    _print(
        json.dumps(
            {
                "files": {
                    status: sum(e.status == status for e in report.manifest.files)
                    for status in ("ok", "review", "failed", "skipped")
                },
                "changes": {
                    "added": len(changes.added),
                    "changed": len(changes.changed),
                    "removed": len(changes.removed),
                    "moved": len(changes.moved),
                    "chunks_added": len(changes.chunks_added),
                    "chunks_changed": len(changes.chunks_changed),
                    "chunks_removed": len(changes.chunks_removed),
                },
                "out": str(out),
                **({"embed": {**asdict(update), "seconds": round(update.seconds, 1)}} if update else {}),
            }
        )
    )


def _names(args, config, namer) -> int:
    from . import nameeval

    try:
        report = nameeval.run_names(Path(args.folder), Path(args.names), config, namer)
        files = nameeval.write_names(report, Path(args.out))
    except (folder.FolderError, EngineUnavailable, OSError, ValueError) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return 1
    for name, why in report.unread.items():
        print(json.dumps({"error": f"{name} was not read: {why}"}), file=sys.stderr)
    shown = {
        role: {"right": s.right, "wrong": s.wrong, "labelled": s.labelled, "covered": s.covered}
        | {"coverage": None if s.coverage is None else round(s.coverage, 3)}
        | {"proposals_right": s.proposals_right, "proposals_wrong": s.proposals_wrong}
        for role, s in (("issuer", report.issuer), ("parties", report.parties))
    }
    _print(
        json.dumps(
            {
                **shown,
                "unquoted": report.unquoted,
                "model": report.model,
                **({"unread": list(report.unread)} if report.unread else {}),
                "files": {k: str(v) for k, v in files.items()},
            }
        )
    )
    return 1 if report.wrong or report.unread else 0


def _chunking(args, config) -> int:
    from . import chunkeval

    retrievers = args.retriever or ("bm25",)
    embedder = None
    if {"vector", "hybrid"} & set(retrievers):
        embedder = LocalEmbedder(
            model_dir=args.embed_models, download=args.embed_download, pin=args.embed_model
        )
        try:
            embedder.check()  # before any file is read
        except (EngineUnavailable, OSError) as error:
            print(json.dumps({"error": str(error)}), file=sys.stderr)
            return 1
    try:
        report = chunkeval.run_chunking(
            Path(args.folder), Path(args.chunking), config, retrievers=retrievers, embedder=embedder
        )
    except (EngineUnavailable, OSError, ValueError) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return 1
    for name, why in report.unread.items():
        print(json.dumps({"error": f"{name} was not read: {why}"}), file=sys.stderr)
    files = chunkeval.write_chunking(report, Path(args.out))
    scores = {
        name: {"top1": s.top1, "top3": s.top3, "top10": s.top10, "mrr": round(s.mrr, 3)}
        for name, s in report.scores.items()
    }
    _print(
        json.dumps(
            {
                "scores": scores,
                "missing": report.missing,
                **({"unread": list(report.unread)} if report.unread else {}),
                "files": {k: str(v) for k, v in files.items()},
            }
        )
    )
    return 1 if report.missing or report.unread else 0


def _layout(args, config) -> int:
    from . import layouteval

    try:
        report = layouteval.run_layout(Path(args.layout), config)
        files = layouteval.write_layout(report, Path(args.out))
    except (OSError, ValueError) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return 1
    _print(
        json.dumps(
            {
                "pages": len(report.pages),
                "totals": {name: layouteval.as_data(score) for name, score in report.totals().items()},
                "files": {k: str(v) for k, v in files.items()},
            }
        )
    )
    return 0


def _also_at(hit) -> str:
    """The line that names the other places of a hit's text, _SHOWN_PLACES at most; "" when there is none."""
    if not hit.also_at:
        return ""
    named = [f"{_plain(place.cite)} [{place.status}]" for place in hit.also_at[:_SHOWN_PLACES]]
    more = len(hit.also_at) - len(named)
    return "\nalso at: " + "; ".join(named + [f"and {more:,} more"] * (more > 0))


def _search(args) -> int:
    """Each hit as `rank. cite [status]` and its text, whitespace collapsed and cut to _SHOWN_CHARS, and where the
    same text stands too, with a blank line between hits, and the note, and "no hits" when there are none, on stderr; or, with --json,
    the whole result. The embedding model's files come from --embed-models or the Hugging Face cache, and
    are fetched only with --embed-download, when a vector index needs them."""
    embedder = LocalEmbedder(
        model_dir=args.embed_models, download=args.embed_download, pin=args.embed_model or EMBED_DEFAULT
    )
    try:
        result = search(
            args.folder,
            args.query,
            k=args.k,
            filters=parse_filters(args.filter),
            retriever=args.retriever,
            embedder=embedder,
            state_dir=args.state_dir,
            all_copies=args.all_copies,
        )
    except (FolderNotIndexed, ValueError) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return 1
    if args.json:
        _print(json.dumps(asdict(result)))
        return 0
    if result.note:
        _say(result.note)
    if not result.hits:
        _say("no hits")
    blocks = []
    for rank, hit in enumerate(result.hits, start=1):
        text = " ".join(hit.text.split())
        shown = text if len(text) <= _SHOWN_CHARS else text[: _SHOWN_CHARS - 1] + "…"
        blocks.append(f"{rank}. {_plain(hit.cite)} [{hit.status}]\n{_plain(shown)}{_also_at(hit)}")
    if blocks:
        _print("\n\n".join(blocks))
    return 0


def _serve(args) -> int:
    """Serve the folder over stdio until the host closes the connection. A folder that is not indexed, or a
    missing ragnaroq[serve], is one line on stderr before anything is served. The embedding model's files
    come from --embed-models or the Hugging Face cache: the server never downloads."""
    from .serve.mcp import run_stdio

    def embedder():
        return LocalEmbedder(
            model_dir=args.embed_models,
            download=False,
            pin=args.embed_model or EMBED_DEFAULT,
            serving=args.folder,  # its messages name `ragnaroq index` to fetch the files, not serve
            state_dir=args.state_dir,
        )

    # Ctrl-C ends the server at once, with no traceback: it writes nothing, and the system releases what it
    # holds. Python's own handler would only cancel the task waiting on stdin, which a terminal never closes.
    try:
        previous = signal.signal(signal.SIGINT, signal.SIG_DFL)
    except ValueError:  # not the main thread: the handler stays the caller's
        previous = None
    try:
        run_stdio(Path(args.folder), embedder_factory=embedder, state_dir=args.state_dir)
    except (EngineUnavailable, FolderNotIndexed) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    finally:
        if previous is not None:
            signal.signal(signal.SIGINT, previous)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
