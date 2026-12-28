"""What the source archive on PyPI holds: what its tests need, and none of the held-out data.

The archive is built from a small tree of placeholders with the real `pyproject.toml` and `MANIFEST.in`, so that
nothing here opens or copies a held-out file."""

import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
GUIDE = ROOT / "CLAUDE.md"
if not GUIDE.exists():
    pytest.skip(
        "the source archive holds no CLAUDE.md, which lists the held-out data", allow_module_level=True
    )

# What goes in: the sets that are open, and what else the tests read.
OPEN = (
    ".github/scripts/already-tested.sh",
    ".github/workflows/release.yml",
    "CHANGELOG.md",
    "docs/limits.md",
    "schemas/document.schema.json",
    "tests/test_model.py",
    "tests/golden/chunks.json",
    "references/README.md",
    "references/chunking/public/page.html",
    "references/chunking/public.questions.jsonl",
    "references/layout/README.md",
    "references/layout/tuning/labels.jsonl",
    "references/names/heldout-a/letter.pdf",
    "references/names/heldout-a.labels.jsonl",
    "references/results/2026-12-08-retrieval-heldout.md",
    "references/retrieval/split.json",
    "references/retrieval/tuning.questions.jsonl",
)


def closed() -> list[str]:
    """The paths of the repository that CLAUDE.md closes."""
    text = GUIDE.read_text(encoding="utf8")
    listed = text.split("## Closed data", 1)[1].split("\nThe audit of ", 1)[0].splitlines()
    return [
        path
        for line in listed
        if line.startswith("- `references/")
        for path in re.findall(r"`(references/[^`]+)`", line)
    ]


def test_the_list_of_closed_data_is_read():
    assert {
        "references/retrieval/heldout.questions.jsonl",
        "references/layout/heldout/",
        "references/layout/heldout-2/",
    } <= set(closed())


def test_the_source_archive_leaves_the_held_out_data_out(tmp_path):
    tree = tmp_path / "tree"
    held = [
        name
        for path in closed()
        for name in ([f"{path}labels.jsonl", f"{path}real/page.pdf"] if path.endswith("/") else [path])
    ]
    for name in (*OPEN, *held, "src/ragnaroq/__init__.py"):
        (tree / name).parent.mkdir(parents=True, exist_ok=True)
        (tree / name).write_text("a placeholder\n" if "src" not in name else "", encoding="utf8")
    for name in ("pyproject.toml", "MANIFEST.in", "README.md", "LICENSE", "NOTICE"):
        shutil.copy(ROOT / name, tree)
    build = "from setuptools.build_meta import build_sdist; build_sdist('dist')"
    done = subprocess.run(
        [sys.executable, "-c", build], cwd=tree, capture_output=True, text=True, timeout=120
    )
    assert done.returncode == 0, done.stderr
    [archive] = (tree / "dist").glob("*.tar.gz")
    with tarfile.open(archive) as packed:
        names = {name.partition("/")[2] for name in packed.getnames()}
    assert names >= {*OPEN, "src/ragnaroq/__init__.py", "pyproject.toml", "LICENSE"}
    assert not names & set(held)
    # nor an empty folder of theirs
    assert not {name for name in names for path in closed() if f"{name}/".startswith(path)}
