"""What a page holds besides what is seen: marks in white, sideways, very small, outside the page. census.py PDF PAGE"""
import sys
from collections import Counter

import pdfplumber

for spec in sys.argv[1:]:
    path, number = spec.rsplit(":", 1)
    page = pdfplumber.open(path).pages[int(number) - 1]
    print("==", spec, page.width, page.height, "chars", len(page.chars), "images", len(page.images), "bbox", page.bbox)
    odd = [c for c in page.chars if not c["upright"] or c["top"] < 0 or c["bottom"] > page.height or c["x0"] < 0
           or c["x1"] > page.width or c["non_stroking_color"] not in (None, (0,), (0, 0, 0), (0, 0, 0, 1), 0, [0], [0, 0, 0, 1], (0.0,), [0.0])]
    kinds = Counter((c["upright"], str(c["non_stroking_color"]), round(c["size"], 1)) for c in odd)
    for (up, colour, size), n in kinds.most_common(8):
        some = [c for c in odd if (c["upright"], str(c["non_stroking_color"]), round(c["size"], 1)) == (up, colour, size)]
        print("  odd", n, "upright" if up else "sideways", colour, size, "x", round(min(c["x0"] for c in some)), round(max(c["x1"] for c in some)),
              "y", round(min(c["top"] for c in some)), round(max(c["bottom"] for c in some)), repr("".join(c["text"] for c in some)[:110]))
    strange = Counter(c["text"] for c in page.chars if len(c["text"]) > 1 or ord(c["text"]) > 126)
    print("  not ascii:", dict(strange))
