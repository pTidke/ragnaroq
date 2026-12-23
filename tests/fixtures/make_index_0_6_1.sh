#!/usr/bin/env bash
# Rebuild tests/fixtures/index_0_6_1: a small synthetic folder and the `.ragnaroq` that ragnaroq 0.6.1, taken
# from its tag, writes for it (engines=[], default Config, a fake names reader), minus the lock, changes.json
# and the combined chunks.jsonl; and keys.json, the reading keys 0.6.1 makes of several settings.
# Usage: tests/fixtures/make_index_0_6_1.sh   (needs the tag v0.6.1 and access to PyPI; python3.12 or newer)
#
# Reproducible: every package it installs is pinned, the Office files have fixed dates, the pdf is made with
# invariant=1, and the fields 0.6.1 stamps with the clock (`created_at` in each document.json, `seconds` in
# each names.json) are rewritten to fixed values. Running it twice gives the same bytes.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
target="$here/index_0_6_1"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

git -C "$here" rev-parse --verify --quiet 'v0.6.1^{commit}' > /dev/null || {
  echo "The tag v0.6.1 is not in this checkout: git fetch origin tag v0.6.1 --no-tags" >&2
  exit 1
}
git -C "$here/../.." archive v0.6.1 src | tar -x -C "$work"
python3 -m venv "$work/venv"
"$work/venv/bin/python" -m pip install --quiet \
  annotated-types==0.8.0 cffi==2.1.1 charset-normalizer==3.5.3 cryptography==50.0.2 defusedxml==0.7.1 \
  et_xmlfile==2.0.0 lxml==6.2.1 markdown-it-py==4.3.0 mdurl==0.1.2 openpyxl==3.1.5 pdfminer.six==20260107 \
  pdfplumber==0.11.11 pillow==13.0.0 pycparser==3.12 pydantic==2.14.4 pydantic_core==2.50.5 pypdf==6.21.4 \
  pypdfium2==5.15.2 python-docx==1.2.0 python-pptx==1.0.2 reportlab==5.1.2 typing-inspection==0.4.5 \
  typing_extensions==4.16.0 xlsxwriter==3.3.5

mkdir -p "$work/source"
"$work/venv/bin/python" - "$work/source" <<'PY'
import re
import sys
import zipfile
from datetime import datetime
from pathlib import Path

import docx
import openpyxl
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

source = Path(sys.argv[1])
fixed = datetime(2026, 1, 1, 0, 0, 0)


def with_fixed_dates(path):
    """Write each member of a zip again, with a fixed date."""
    with zipfile.ZipFile(path) as archive:
        members = [(item.filename, archive.read(item.filename)) for item in archive.infolist()]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in members:
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, data)


(source / "notice.md").write_text(
    "# Notice 7\n\nIssued by the Central Board of Direct Taxes.\n\n"
    "The Board sets the rate for the year.\n\nFiling is due in March.\n",
    encoding="utf8",
)
(source / "rates.csv").write_text("Year,Rate\n2025,7.5\n2026,8.0\n", encoding="utf8")
document = docx.Document()
document.add_heading("Services Agreement", level=1)
document.add_paragraph("This Agreement is made between Acme Ltd and Beta Corp.")
document.add_paragraph("Acme Ltd will supply the goods and Beta Corp will pay for them.")
document.add_paragraph("IN WITNESS WHEREOF the parties have signed this Agreement.")
properties = document.core_properties
properties.created = properties.modified = properties.last_printed = fixed
document.save(source / "contract.docx")
with_fixed_dates(source / "contract.docx")
book = openpyxl.Workbook()
book.active.append(["Berth", "Fee"])
book.active.append(["North", 12])
book.properties.created = book.properties.modified = fixed
book.save(source / "late.xlsx")
with zipfile.ZipFile(source / "late.xlsx") as archive:
    members = {item.filename: archive.read(item.filename) for item in archive.infolist()}
core = members["docProps/core.xml"].decode("utf8")
members["docProps/core.xml"] = re.sub(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", "2026-01-01T00:00:00Z", core).encode("utf8")
with zipfile.ZipFile(source / "late.xlsx", "w") as archive:
    for name, data in members.items():
        archive.writestr(name, data)
with_fixed_dates(source / "late.xlsx")
page = canvas.Canvas(str(source / "circular.pdf"), pagesize=letter, invariant=1)
page.setFont("Helvetica-Bold", 20)
page.drawString(72, 700, "Circular 12")
page.setFont("Helvetica", 12)
page.drawString(72, 670, "Issued by the Central Board of Direct Taxes.")
page.drawString(72, 650, "The deadline for filing is the last day of March.")
page.save()
PY

PYTHONPATH="$work/src" "$work/venv/bin/python" - "$work/source" "$work/keys.json" <<'PY'
import json
import re
import sys
from dataclasses import replace
from pathlib import Path

import ragnaroq
from ragnaroq import Config, folder, isolation
from ragnaroq.readers import ReaderUnavailable

assert ragnaroq.__version__ == "0.6.1"
root, keys = Path(sys.argv[1]), Path(sys.argv[2])


class Namer:
    """The `FakeNamer` of tests/conftest.py, answering every document alike."""

    name = "fake"

    def version(self):
        return "fake 1"

    def read(self, places, seconds):
        return json.dumps({"issuer": ["Central Board of Direct Taxes"], "parties": ["Acme Ltd", "Beta Corp"]})


class Named:
    def __init__(self, name, version):
        self.name, self._version = name, version

    def version(self):
        return self._version


real = isolation.read_file


def read_file(data, name, *args, **kwargs):  # as on a computer without the Excel reader
    if name == "late.xlsx":
        raise ReaderUnavailable("Reading this file needs openpyxl, which is not installed.")
    return real(data, name, *args, **kwargs)


isolation.read_file = read_file
report = folder.index(root, Config(), engines=[], namer=Namer())
assert {e.path: e.status for e in report.manifest.files if e.status != "ok"} == {
    "circular.pdf": "review",
    "late.xlsx": "failed",
}
for found in (root / ".ragnaroq").glob("files/*/document.json"):
    text = found.read_text(encoding="utf8")
    found.write_text(re.sub(r'("created_at": *")[^"]*"', r'\g<1>2026-01-01T00:00:00+00:00"', text), encoding="utf8")
for found in (root / ".ragnaroq").glob("files/*/names.json"):
    text = found.read_text(encoding="utf8")
    found.write_text(re.sub(r'("seconds": *)[0-9.e-]+', r"\g<1>0.0", text), encoding="utf8")

formats = ("pdf", "docx", "xlsx", "pptx", "html", "md", "json", "xml", "csv")
cases = [
    {},
    {"engines": [["tesseract", "5.3.4"]]},
    {
        "config": {
            "dpi": 300,
            "languages": ["eng", "hin"],
            "exclude_scripts": ["Deva"],
            "max_bytes": 5000000,
            "max_pages": 20,
            "chunk_chars": 900,
            "low_res_render_dpi": 400,
            "page_timeout_seconds": 30.0,
            "page_memory_mb": 1024,
            "file_timeout_seconds": 60.0,
            "max_cells": 5000,
            "max_image_bytes": 1000000,
        },
        "policy": {"min_similarity": 0.95, "same_letters": True, "third_reader_neighbour_words": 5},
        "engines": [["tesseract", "5.3.4"], ["easyocr", "1.7.2"]],
        "third": ["paddle-vl", "1"],
        "describe": ["smol", "2"],
    },
    {"policy": {"accept_native_without_crosscheck": True, "accept_single_ocr_reading": True}},
]
for case in cases:
    given = {k: tuple(v) if isinstance(v, list) else v for k, v in case.get("config", {}).items()}
    config = replace(Config(), **given, policy=replace(Config().policy, **case.get("policy", {})))
    third, describe = (Named(*case[k]) if k in case else None for k in ("third", "describe"))
    settings = folder._settings(config, [Named(*one) for one in case.get("engines", [])], third, describe)
    case["keys"] = {fmt: folder._hash(settings, fmt) for fmt in formats}
readers = {fmt: folder._reader_name(fmt) for fmt in formats}
keys.write_text(json.dumps({"readers": readers, "cases": cases}, indent=1) + "\n", encoding="utf8")
PY

rm -rf "$target"
mkdir -p "$target"
cp -R "$work/source" "$target/source"
cp -R "$work/source/.ragnaroq" "$target/state"
cp "$work/keys.json" "$target/keys.json"
rm -rf "$target/source/.ragnaroq" "$target/state/lock" "$target/state/tmp" "$target/state/changes.json" "$target/state/chunks.jsonl"
cat > "$target/README.md" <<'TXT'
# A folder indexed by ragnaroq 0.6.1

`source/` is the folder; `state/` is its `.ragnaroq` as `ragnaroq index` 0.6.1 left it (run from its tag by
`tests/fixtures/make_index_0_6_1.sh`, `engines=[]`, default `Config`, with the fake names reader of the tests),
minus the lock, `changes.json` and the combined `chunks.jsonl`. `late.xlsx` failed with `reader.unavailable`,
as it does on a computer without the Excel reader.

`keys.json` holds the reading key 0.6.1 makes for each format under four settings, and the names and versions
of the readers it made them with, which are part of a key.

The files are synthetic (python-docx, openpyxl and reportlab; no private data). The script pins every package
it installs and rewrites the fields that 0.6.1 stamps with the clock, so running it twice gives the same bytes.
TXT
