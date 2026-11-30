#!/usr/bin/env bash
# Rebuild tests/fixtures/index_0_4: a small synthetic folder and the `.ragnaroq` that
# ragnaroq==0.4.0 from PyPI writes for it (engines=[], default Config), minus the lock, changes.json
# and the combined chunks.jsonl (as tests/fixtures/index_0_3 is).
# Usage: tests/fixtures/make_index_0_4.sh   (needs network access to PyPI; python3.12 or newer)
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
target="$here/index_0_4"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

python3 -m venv "$work/venv"
"$work/venv/bin/python" -m pip install --quiet "ragnaroq[formats]==0.4.0" reportlab

mkdir -p "$work/source"
"$work/venv/bin/python" - "$work/source" <<'PY'
import sys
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
document.save(source / "contract.docx")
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
The files are synthetic (python-docx and reportlab with `invariant=1`; no private data).

A manifest's `settings` hash holds the installed reader versions, so the tests write it again for the
readers installed here before using the manifest.
TXT
