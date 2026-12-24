"""Check labels.jsonl against the PDFs with another program than the one that wrote it (PDFium, not pdfplumber):
every character that is printed stands in exactly one labelled box, and each box holds the letters and digits
of its label, from left to right (upwards for a line that runs up the page). Also the hashes, the form of each
line, and that no two lines of a page are the same line."""

import ctypes
import hashlib
import json
import sys
import unicodedata
from collections import Counter
from pathlib import Path

import pypdfium2
import pypdfium2.raw as c

HERE = Path(__file__).resolve().parent


def letters(text):
    return "".join(x for x in unicodedata.normalize("NFKC", text).casefold() if x.isalnum())


def characters(document, number):
    """Each character of a page that is no blank: what it is, and its box from the top left."""
    page = document[number - 1]
    text, height = page.get_textpage(), page.get_height()
    left, right, bottom, top = (ctypes.c_double() for _ in range(4))
    cell = c.FS_RECTF()
    for at in range(c.FPDFText_CountChars(text)):
        if c.FPDFText_IsGenerated(text, at) == 1:
            continue
        code = c.FPDFText_GetUnicode(text, at)
        said = "-" if code in (2, 0xFFFE) else chr(code)
        if not said.strip():
            continue
        if not c.FPDFText_GetCharBox(text, at, left, right, bottom, top):
            raise ValueError("a character without a box")
        # a comma hangs below its line and a quotation mark stands high: the height is that of the whole cell
        if not c.FPDFText_GetLooseCharBox(text, at, cell):
            raise ValueError("a character without a cell")
        turned = c.FPDFText_GetCharAngle(text, at) > 0.1
        x0, x1 = (cell.left, cell.right) if turned else (left.value, right.value)
        y0, y1 = (bottom.value, top.value) if turned else sorted((cell.bottom, cell.top))
        ink = (left.value, height - top.value, right.value, height - bottom.value)
        yield said, (x0, height - y1, x1, height - y0), ink


bad = 0
rows = [json.loads(row) for row in (HERE / "labels.jsonl").read_text(encoding="utf8").splitlines()]
for row in rows:
    data = (HERE / row["file"]).read_bytes()
    problems = []
    if hashlib.sha256(data).hexdigest() != row["sha256"]:
        problems.append("another PDF")
    document = pypdfium2.PdfDocument(data)
    wide_, high_ = document[row["page"] - 1].get_size()
    lines = row["lines"]
    held = [[] for _ in lines]
    count = 0
    inks, cells = [[] for _ in lines], [[] for _ in lines]
    for said, (x0, y0, x1, y1), ink in characters(document, row["page"]):
        count += 1
        x, y = (x0 + x1) / 2, (y0 + y1) / 2
        inside = [n for n, line in enumerate(lines) if line["box"][0] - 0.06 <= x <= line["box"][2] + 0.06
                  and line["box"][1] - 0.06 <= y <= line["box"][3] + 0.06]
        if len(inside) != 1:
            problems.append(f"{said!r} at {x:.1f}, {y:.1f} is in {len(inside)} boxes "
                            f"{[lines[n]['text'][:30] for n in inside]}")
        for n in inside:
            held[n].append((said, x, y))
            inks[n].append(ink)
            cells[n].append((x0, y0, x1, y1))
    for line, chars in zip(lines, held, strict=True):
        x0, y0, x1, y1 = line["box"]
        up = y1 - y0 > 3 * (x1 - x0)
        chars.sort(key=lambda one: -one[2] if up else one[1])
        if letters("".join(said for said, _, _ in chars)) != letters(line["text"]):
            problems.append(f"the box of {line['text']!r} holds {''.join(s for s, _, _ in chars)!r}")
        if set(line) != {"text", "box", "role", "heading", "level"} or not line["text"].strip():
            problems.append(f"the form of {line}")
        if line["role"] not in ("body", "table", "note", "furniture") or line["heading"] not in (True, False, None):
            problems.append(f"the role or heading of {line}")
        if line["role"] == "furniture" and line["heading"] is not False:
            problems.append(f"furniture that is a heading: {line}")
        if not (0 <= x0 < x1 <= wide_ and 0 <= y0 < y1 <= high_):
            problems.append(f"the box of {line}")
    # The middle of what is seen of a line, and of its cells, stands in its own box and in no other
    for n, boxes in [*enumerate(inks), *enumerate(cells)]:
        if not boxes:
            problems.append(f"nothing stands in the box of {lines[n]['text']!r}")
            continue
        x0, y0, x1, y1 = (pick(one[edge] for one in boxes) for edge, pick in enumerate((min, min, max, max)))
        x, y = (x0 + x1) / 2, (y0 + y1) / 2
        inside = [m for m, line in enumerate(lines) if line["box"][0] <= x <= line["box"][2]
                  and line["box"][1] <= y <= line["box"][3]]
        if inside != [n]:
            problems.append(f"the middle of {lines[n]['text']!r} is in the boxes {[lines[m]['text'] for m in inside]}")
    for n, one in enumerate(lines):
        for other in lines[n + 1:]:
            (a, b, c_, d), (e, f, g, h) = one["box"], other["box"]
            wide, high = min(c_, g) - max(a, e), min(d, h) - max(b, f)
            if wide > 0 and high > 0.3 * min(d - b, h - f):
                problems.append(f"{one['text']!r} and {other['text']!r} lie on each other")
    twice = [box for box, n in Counter(tuple(line["box"]) for line in lines).items() if n > 1]
    if twice:
        problems.append(f"boxes used twice: {twice}")
    roles = Counter(line["role"] for line in lines)
    marks = Counter(str(line["heading"]) for line in lines)
    print(row["file"], row["page"], count, "characters", len(lines), "lines", dict(roles), dict(marks), "" if not problems else "PROBLEMS")
    for problem in problems[:12]:
        print("   ", problem)
    bad += len(problems)
print("pages", len(rows), "pdfs", len({row["file"] for row in rows}), "problems", bad)
sys.exit(bool(bad))
