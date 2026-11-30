"""The names bake-off: score each candidate model on the names tuning set, each in its own process.

Run from the repository root, with the semantic extra installed:

    python references/names/bakeoff.py --models DIR [--pins qwen3-1.7b,qwen3-0.6b] [--limit N] [--out FILE]

`DIR` holds one folder per pin key (`DIR/qwen3-1.7b`, `DIR/qwen3-0.6b`) with that pin's files, as
`--semantic-download` fetches them; the pins' checksums are checked before anything is loaded. Each
candidate runs in a child process of its own, offline (`HF_HUB_OFFLINE=1`), so that its peak resident memory
is its own. The child runs `nameeval.run_names` on `tuning/` against `tuning.labels.jsonl`, with a limit of
600 seconds per document so that no candidate's times are cut short, and scores under `--trust-native`, as
`ragnaroq evaluate --names` does (plan deviation 11).

`--limit N` is a dry run: the first N files of the tuning set, in path order, and their label lines are
copied to a temporary folder and only those are run. The report (`--out`, markdown) and the raw results
beside it (the same name with `.json`) are the same for the same commit, model files and machine, apart from
the times and the memory. Nothing here opens a held-out set.
"""

import argparse
import datetime as dt
import json
import os
import platform
import resource
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import traceback
from dataclasses import replace
from pathlib import Path

from ragnaroq import nameeval
from ragnaroq.config import Config, NamesSettings
from ragnaroq.semantic.namer import CANDIDATES, LocalNamer
from ragnaroq.semantic.stage import ReaderTimeout

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
TUNING = HERE / "tuning"
LABELS = HERE / "tuning.labels.jsonl"
OUT = ROOT / "references" / "results" / "2026-11-30-names-bakeoff.md"
SECONDS = 600.0  # per document: high enough that no candidate's times are cut short
FLOOR_GIB = 6.0  # the memory floor: peak resident memory of at most 6 GiB (plan deviation 9)
GIB = 1024**3

NOT_RUN = [
    "Gemma 4 E2B and Qwen3-4B, the larger models the design named, fit within the floor only when "
    "quantised. Loading either with torch alone needs 8 to 10 GB before any quantisation, more than the "
    "floor of 6 GiB of peak resident memory, and the one CPU route that avoids that, llama.cpp, has no "
    "wheel for this platform (plan deviation 10).",
    "SmolLM3-3B was dropped before the bake-off: its chat template writes today's date into the prompt, so "
    "the same document would be asked a different question each day and its names would not be repeatable. "
    "The names model refuses a chat template that reads the date.",
]


# ------------------------------------------------------------------------------------------- the child


def peak_rss_kib() -> int:
    """This process's peak resident memory in KiB (`ru_maxrss` is KiB on Linux and bytes on macOS)."""
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak // 1024 if sys.platform == "darwin" else peak


class CountedNamer(LocalNamer):
    """The candidate, counting the documents it is asked about and the reads that time out or fail. The names
    stage records a failed read as a flag and goes on, so without the count a model that fails on every
    document would look like one that finds nothing, with no wrong value."""

    def __init__(self, model_dir: str, pin: str):
        super().__init__(model_dir=model_dir, pin=pin)
        self.asked = self.timeouts = self.failures = 0

    def read(self, places, seconds):
        self.asked += 1
        try:
            return super().read(places, seconds)
        except ReaderTimeout:
            self.timeouts += 1
            raise
        except Exception:
            self.failures += 1
            raise


def child(pin: str, models: Path, folder: Path, labels: Path, result: Path) -> int:
    """Name and score `folder` with one candidate, and write the report, the read counts, the peak memory and
    the wall time to `result` as JSON. Returns the exit status."""
    started = time.monotonic()
    try:
        config = replace(Config(), names=NamesSettings(seconds=SECONDS))
        namer = CountedNamer(model_dir=str(models / pin), pin=pin)
        namer.check()
        namer.prepare()  # a model that cannot be loaded fails the run here, not as one flag per document
        report = nameeval.run_names(folder, labels, config, namer)
        wall = time.monotonic() - started
        with tempfile.TemporaryDirectory(prefix="bakeoff-report-") as scratch:
            written = nameeval.write_names(report, Path(scratch))
            data = json.loads(written["json"].read_text(encoding="utf8"))
        data["reads"] = {"asked": namer.asked, "timeouts": namer.timeouts, "failures": namer.failures}
        status = 0
    except Exception as error:
        traceback.print_exc()
        wall = time.monotonic() - started
        data = {"error": f"{type(error).__name__}: {error}"}
        status = 1
    data["wall_seconds"] = wall
    data["peak_rss_kib"] = peak_rss_kib()
    result.write_text(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf8")
    return status


# ------------------------------------------------------------------------------------------ the parent


def tuning_files(root: Path) -> list[str]:
    """The files of the set, relative and in path order; hidden things and `.ragnaroq` are left out, as an
    index run leaves them out."""
    found = []
    for path in root.rglob("*"):
        relative = path.relative_to(root)
        if path.is_file() and not any(part.startswith(".") for part in relative.parts):
            found.append(relative.as_posix())
    return sorted(found)


def dry_set(files: list[str], scratch: Path) -> tuple[Path, Path, int]:
    """Copy `files` of the tuning set and their label lines into `scratch`: the folder, the labels and the
    number of label lines kept."""
    folder = scratch / "tuning"
    for name in files:
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(TUNING / name, target)
    wanted = set(files)
    kept = [
        line
        for line in LABELS.read_text(encoding="utf8").splitlines()
        if line.strip() and json.loads(line).get("path") in wanted
    ]
    labels = scratch / "tuning.labels.jsonl"
    labels.write_text("".join(line + "\n" for line in kept), encoding="utf8")
    return folder, labels, len(kept)


def run_candidate(pin: str, models: Path, folder: Path, labels: Path) -> dict:
    """Run one candidate in a child process and return what it wrote, or why it wrote nothing."""
    with tempfile.TemporaryDirectory(prefix="bakeoff-") as scratch:
        result = Path(scratch) / "result.json"
        command = [
            sys.executable,
            str(Path(__file__).resolve()),
            "--child",
            pin,
            "--models",
            str(models),
            "--folder",
            str(folder),
            "--labels",
            str(labels),
            "--result",
            str(result),
        ]
        started = time.monotonic()
        done = subprocess.run(command, env={**os.environ, "HF_HUB_OFFLINE": "1"}, check=False)
        if result.is_file():
            return json.loads(result.read_text(encoding="utf8"))
    if done.returncode < 0:
        why = f"the process was killed by {signal.Signals(-done.returncode).name}"
    else:
        why = f"the process exited with status {done.returncode} and wrote no result"
    return {"error": why, "wall_seconds": time.monotonic() - started, "peak_rss_kib": None}


def commit() -> str:
    try:
        head = subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
        changed = subprocess.run(
            ["git", "-C", str(ROOT), "status", "--porcelain", "--untracked-files=no"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "not known (no git checkout)"
    return f"{head} with changes not committed" if changed else head


def machine() -> dict:
    try:
        memory = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (ValueError, OSError):
        memory = None
    return {
        "cpus": os.cpu_count(),
        "ram_bytes": memory,
        "os": f"{platform.system()} {platform.release()} {platform.machine()}",
        "python": platform.python_version(),
    }


# ------------------------------------------------------------------------------------------ the report


def _share(value: float | None) -> str:
    return "none labelled" if value is None else f"{value:.1%}"


def _gib(kib: int | None) -> str:
    return "not measured" if kib is None else f"{kib * 1024 / GIB:.2f} GiB"


def _within(kib: int | None) -> str:
    return "not measured" if kib is None else "yes" if kib * 1024 <= FLOOR_GIB * GIB else "no"


def _duration(seconds: float) -> str:
    return f"{seconds:.0f} s" if seconds < 60 else f"{seconds:.0f} s ({seconds / 60:.1f} min)"


def _seconds(summary: dict | None, name: str) -> str:
    return "none read" if summary is None else f"{summary[name]:.2f}"


def summary_rows(results: dict) -> list[str]:
    lines = [
        "| Candidate | Wrong values (issuer, parties) | Coverage (issuer, parties) | Reads failed, timed out "
        "| Median seconds | Peak resident memory | Within 6 GiB |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for pin, data in results.items():
        if "error" in data:
            lines.append(
                f"| {pin} | failed | failed | failed | failed | {_gib(data['peak_rss_kib'])} | failed |"
            )
            continue
        issuer, parties = data["issuer"], data["parties"]
        lines.append(
            f"| {pin} | {issuer['wrong']}, {parties['wrong']} "
            f"| {_share(issuer['coverage'])}, {_share(parties['coverage'])} "
            f"| {data['reads']['failures']}, {data['reads']['timeouts']} "
            f"| {_seconds(data['seconds_summary'], 'median')} | {_gib(data['peak_rss_kib'])} "
            f"| {_within(data['peak_rss_kib'])} |"
        )
    return lines


def candidate_section(pin: str, data: dict) -> list[str]:
    lines = [f"## {pin}", ""]
    if "error" in data:
        return lines + [
            f"The run failed: {data['error'].rstrip('.')}.",
            "",
            f"Peak resident memory: {_gib(data['peak_rss_kib'])}. Wall time: {_duration(data['wall_seconds'])}.",
            "",
        ]
    issuer, parties = data["issuer"], data["parties"]
    summary = data["seconds_summary"]
    lines += [f"Model: {data['model']}", "", "| | Issuer | Parties |", "| --- | --- | --- |"]
    for title, field in (
        ("Right values", "right"),
        ("Wrong values", "wrong"),
        ("Labelled entities", "labelled"),
        ("Covered entities", "covered"),
    ):
        lines.append(f"| {title} | {issuer[field]} | {parties[field]} |")
    lines += [
        f"| Coverage | {_share(issuer['coverage'])} | {_share(parties['coverage'])} |",
        f"| Proposals right | {issuer['proposals_right']} | {parties['proposals_right']} |",
        f"| Proposals wrong | {issuer['proposals_wrong']} | {parties['proposals_wrong']} |",
        "",
        "| Run | |",
        "| --- | --- |",
        f"| Names the model gave that the text does not hold (dropped) | {data['unquoted']} |",
        f"| Documents the model was asked about | {data['reads']['asked']} |",
        f"| Reads that timed out | {data['reads']['timeouts']} |",
        f"| Reads that failed (no names taken) | {data['reads']['failures']} |",
        f"| Documents timed (answered or timed out) | {len(data['seconds'])} |",
        f"| Seconds per document, median | {_seconds(summary, 'median')} |",
        f"| Seconds per document, 95th percentile | {_seconds(summary, 'p95')} |",
        f"| Seconds per document, maximum | {_seconds(summary, 'maximum')} |",
        f"| Peak resident memory | {_gib(data['peak_rss_kib'])} |",
        f"| Wall time (copy, read, load the model, name, score) | {_duration(data['wall_seconds'])} |",
        "",
        "### Wrong values",
        "",
    ]
    lines += [f"- {w['path']} ({w['role']}): {w['value']!r}: {w['reason']}" for w in data["wrong"]] or [
        "None."
    ]
    lines += ["", "### Missed", ""]
    lines += [f"- {m['path']} ({m['role']}): {m['id']}: {', '.join(m['names'])}" for m in data["missed"]] or [
        "None."
    ]
    if data["unread"]:
        lines += ["", "### Not read", ""]
        lines += [f"- {path}: {why}" for path, why in sorted(data["unread"].items())]
    return lines + [""]


def write_report(out: Path, run: dict, results: dict) -> tuple[Path, Path]:
    box = run["machine"]
    ram = "RAM not known" if box["ram_bytes"] is None else f"{box['ram_bytes'] / GIB:.1f} GiB RAM"
    if run["limit"] is None:
        scope = (
            f"Set: references/names/tuning, {len(run['files'])} files, labelled in "
            "references/names/tuning.labels.jsonl."
        )
    else:
        scope = (
            f"Dry run: the first {len(run['files'])} of the {run['set_files']} files of references/names/tuning "
            f"in path order, with their {run['label_lines']} label lines, copied to a temporary folder."
        )
    lines = [
        "# Names bake-off",
        "",
        f"Made with: {run['command']}",
        f"Commit: {run['commit']}",
        f"Machine: {box['cpus']} CPUs, {ram}, {box['os']}, Python {box['python']}",
        f"Date: {run['date']} (UTC)",
        scope,
        "",
        "Each candidate ran in a process of its own, offline, with a limit of "
        f"{SECONDS:.0f} seconds per document. The results were scored with --trust-native: lines a text layer "
        "gives are accepted without an OCR cross-check, as `ragnaroq evaluate --names` scores them (plan "
        "deviation 11). Peak resident memory is the child process's `ru_maxrss`. The times and the memory "
        "change from run to run; every other figure is the same for the same commit, model files and machine.",
        "",
        "## Summary",
        "",
        *summary_rows(results),
        "",
    ]
    for pin, data in results.items():
        lines += candidate_section(pin, data)
    lines += ["## Not run", ""]
    lines += [f"- {text}" for text in NOT_RUN]
    lines += [f"- {pin}: a candidate, not asked for in this run (--pins)." for pin in run["not_asked"]]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf8")
    raw = out.with_suffix(".json")
    data = {**run, "trust_native": True, "seconds_limit": SECONDS, "not_run": NOT_RUN, "candidates": results}
    raw.write_text(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf8")
    return out, raw


# ------------------------------------------------------------------------------------------- main


def positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError(f"must be at least 1, not {value}")
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--models", type=Path, required=True, help="one folder per pin key, with its files")
    parser.add_argument("--pins", default=",".join(CANDIDATES), help="comma-separated pin keys")
    parser.add_argument("--limit", type=positive, help="a dry run on the first N tuning files")
    parser.add_argument("--out", type=Path, default=OUT, help="the markdown report; the JSON goes beside it")
    parser.add_argument("--child", help=argparse.SUPPRESS)
    parser.add_argument("--folder", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--labels", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--result", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.child:
        return child(args.child, args.models, args.folder, args.labels, args.result)

    pins = [pin.strip() for pin in args.pins.split(",") if pin.strip()]
    unknown = [pin for pin in pins if pin not in CANDIDATES]
    if not pins or unknown or len(set(pins)) != len(pins):
        parser.error(f"--pins takes distinct keys among {', '.join(CANDIDATES)}, not {args.pins!r}")
    for pin in pins:
        if not (args.models / pin).is_dir():
            parser.error(f"{args.models / pin} is not a folder")

    every = tuning_files(TUNING)
    files = every if args.limit is None else every[: args.limit]
    command = f"python references/names/bakeoff.py --models DIR --pins {','.join(pins)}"
    run = {
        "command": command + ("" if args.limit is None else f" --limit {args.limit}"),
        "commit": commit(),
        "machine": machine(),
        "date": dt.datetime.now(dt.UTC).date().isoformat(),
        "limit": args.limit,
        "set_files": len(every),
        "files": files,
        "not_asked": [pin for pin in CANDIDATES if pin not in pins],
    }
    results: dict[str, dict] = {}
    with tempfile.TemporaryDirectory(prefix="bakeoff-set-") as scratch:
        if args.limit is None:
            folder, labels = TUNING, LABELS
            run["label_lines"] = sum(
                1 for line in LABELS.read_text(encoding="utf8").splitlines() if line.strip()
            )
        else:
            folder, labels, run["label_lines"] = dry_set(files, Path(scratch))
        for pin in pins:
            print(f"{pin}: naming {len(files)} files", file=sys.stderr, flush=True)
            results[pin] = run_candidate(pin, args.models.resolve(), folder, labels)
            data = results[pin]
            done = data.get("error") or f"peak {_gib(data['peak_rss_kib'])}"
            print(f"{pin}: {done}, {_duration(data['wall_seconds'])}", file=sys.stderr, flush=True)
    for path in write_report(args.out, run, results):
        print(path)
    return 1 if any("error" in data for data in results.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
