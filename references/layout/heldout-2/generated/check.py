"""Check the labels of this folder against the characters of its PDFs, read with pdfplumber.

Run with:  cd THIS_FOLDER && PYTHONPATH=references/layout python check.py [FOLDER]

Every visible character must stand in exactly one labelled box, every box must hold the letters of its label
in its order, and the middle of a labelled line may lie in no other box. No reader of the project takes part.
"""

import hashlib
import sys
import unicodedata
from pathlib import Path

import labels
import pdfplumber

HERE = Path(__file__).resolve().parent


def solid(text: str) -> str:
    """The text without spaces, its raised digits as plain ones."""
    return "".join(c for c in unicodedata.normalize("NFKC", text) if not c.isspace())


def check(folder: Path) -> int:
    wrong = 0
    rows = labels.load(folder)
    for row in rows:
        data = (folder / row["file"]).read_bytes()
        name = f"{row['file']} {row['page']}"
        faults = [] if hashlib.sha256(data).hexdigest() == row["sha256"] else ["another PDF"]
        with pdfplumber.open(folder / row["file"]) as pdf:
            page = pdf.pages[row["page"] - 1]
            chars = [c for c in page.chars if not c["text"].isspace()]
            wide, high = page.width, page.height
        held = [[] for _ in row["lines"]]
        for char in chars:
            x, y = (char["x0"] + char["x1"]) / 2, (char["top"] + char["bottom"]) / 2
            at = [
                n
                for n, line in enumerate(row["lines"])
                if line["box"][0] <= x <= line["box"][2] and line["box"][1] <= y <= line["box"][3]
            ]
            if len(at) != 1:
                faults.append(f"{char['text']!r} at {x:.0f}, {y:.0f} stands in {len(at)} boxes")
            for n in at:
                held[n].append(char)
        for n, line in enumerate(row["lines"]):
            text = solid("".join(c["text"] for c in sorted(held[n], key=lambda c: c["x0"])))
            if text != solid(line["text"]):
                faults.append(f"line {n + 1} holds {text!r} and not {solid(line['text'])!r}")
            x0, top, x1, bottom = line["box"]
            if not (0 <= x0 < x1 <= wide and 0 <= top < bottom <= high):
                faults.append(f"line {n + 1} is outside the page")
            x, y = (x0 + x1) / 2, (top + bottom) / 2
            for m, other in enumerate(row["lines"]):
                box = other["box"]
                if m != n and box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                    faults.append(f"the middle of line {n + 1} lies in line {m + 1}")
        print(f"{name}: {len(row['lines'])} lines, {len(chars)} characters, {len(faults)} faults")
        for fault in faults[:12]:
            print("   ", fault)
        wrong += len(faults)
    return wrong


if __name__ == "__main__":
    sys.exit(1 if check(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE) else 0)
