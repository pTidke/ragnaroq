#!/usr/bin/env bash
# Rebuild tests/fixtures/index_0_4: a small synthetic folder and the `.ragnaroq` that
# ragnaroq==0.4.0 from PyPI writes for it (engines=[], default Config), minus the lock, changes.json
# and the combined chunks.jsonl (as tests/fixtures/index_0_3 is).
# Usage: tests/fixtures/make_index_0_4.sh   (needs network access to PyPI; python3.12 or newer)
#
# Reproducible: every package it installs is pinned, the docx has fixed core-properties dates and zip
# timestamps, the pdf is made with invariant=1, and the one field 0.4.0 stamps with the clock
# (`created_at` in each document.json) is rewritten to a fixed value. Running it twice gives the same bytes.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
target="$here/index_0_4"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

python3 -m venv "$work/venv"
"$work/venv/bin/python" -m pip install --quiet \
  annotated-types==0.8.0 cffi==2.1.1 charset-normalizer==3.5.3 cryptography==50.0.2 defusedxml==0.7.1 \
  et_xmlfile==2.0.0 lxml==6.2.1 markdown-it-py==4.3.0 mdurl==0.1.2 openpyxl==3.1.5 pdfminer.six==20260107 \
  pdfplumber==0.11.11 pillow==13.0.0 pycparser==3.12 pydantic==2.14.4 pydantic_core==2.50.5 pypdf==6.21.4 \
  pypdfium2==5.15.2 python-docx==1.2.0 python-pptx==1.0.2 reportlab==5.1.2 typing-inspection==0.4.5 \
  typing_extensions==4.16.0 xlsxwriter==3.3.5 ragnaroq==0.4.0

mkdir -p "$work/source"
"$work/venv/bin/python" - "$work/source" <<'PY'
import sys
import zipfile
from datetime import datetime
from pathlib import Path

import docx
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

source = Path(sys.argv[1])
(source / "notice.md").write_text(
    "# Notice 7\n\nIssued by the Central Board of Direct Taxes (CBDT).\n\n"
    "The Board sets the rate for the year.\n\nFiling is due in March.\n",
    encoding="utf8",
)
(source / "ruling.md").write_text(
    "# Ruling 3\n\nIssued by the CBDT.\n\nThe ruling applies to every filer.\n", encoding="utf8"
)
document = docx.Document()
document.add_heading("Services Agreement", level=1)
document.add_paragraph("This Agreement is made between Acme Ltd and Beta Corp.")
document.add_paragraph("Acme Ltd will supply the goods and Beta Corp will pay for them.")
fixed = datetime(2026, 1, 1, 0, 0, 0)
properties = document.core_properties
properties.created = properties.modified = properties.last_printed = fixed
document.save(source / "contract.docx")
# python-docx writes each zip member with the clock's time: write them again with a fixed one
with zipfile.ZipFile(source / "contract.docx") as archive:
    members = [(item.filename, archive.read(item.filename)) for item in archive.infolist()]
with zipfile.ZipFile(source / "contract.docx", "w", zipfile.ZIP_DEFLATED) as archive:
    for name, data in members:
        info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        archive.writestr(info, data)
page = canvas.Canvas(str(source / "circular.pdf"), pagesize=letter, invariant=1)
page.setFont("Helvetica-Bold", 20)
page.drawString(72, 700, "Circular 12")
page.setFont("Helvetica", 12)
page.drawString(72, 670, "Issued by the Central Board of Direct Taxes.")
page.drawString(72, 650, "The deadline for filing is the last day of March.")
page.save()
PY

"$work/venv/bin/python" - "$work/source" <<'PY'
import sys

from ragnaroq import Config, folder

folder.index(sys.argv[1], Config(), engines=[])
PY

"$work/venv/bin/python" - "$work/source/.ragnaroq" <<'PY'
import re
import sys
from pathlib import Path

for found in Path(sys.argv[1]).glob("files/*/document.json"):
    text = found.read_text(encoding="utf8")
    found.write_text(re.sub(r'("created_at": *")[^"]*"', r'\g<1>2026-01-01T00:00:00+00:00"', text), encoding="utf8")
PY

rm -rf "$target"
mkdir -p "$target"
cp -R "$work/source" "$target/source"
cp -R "$work/source/.ragnaroq" "$target/state"
rm -rf "$target/source/.ragnaroq" "$target/state/lock" "$target/state/tmp" "$target/state/changes.json" "$target/state/chunks.jsonl"
cat > "$target/README.md" <<'TXT'
# A folder indexed by ragnaroq 0.4.0

`source/` is the folder; `state/` is its `.ragnaroq` as `ragnaroq index` 0.4.0 left it (installed from
PyPI into a temporary venv by `tests/fixtures/make_index_0_4.sh`, `engines=[]`, default `Config`), minus
the lock, `changes.json` and the combined `chunks.jsonl`. Its chunks have no `issuer` or `parties` key.
The files are synthetic (python-docx and reportlab with `invariant=1`; no private data). The script pins
every package it installs, fixes the docx dates, and rewrites the one clock field 0.4.0 stamps
(`created_at` in each `document.json`) to `2026-01-01T00:00:00+00:00`, so running it twice gives the
same bytes.

A manifest's `settings` hash holds the installed reader versions, so the tests write it again for the
readers installed here before using the manifest.
TXT
