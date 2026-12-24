"""List the labelled lines of a page: show.py FILE PAGE"""
import json
import sys
from pathlib import Path

for row in map(json.loads, (Path(__file__).resolve().parent / "labels.jsonl").read_text(encoding="utf8").splitlines()):
    if row["file"] == sys.argv[1] and str(row["page"]) == sys.argv[2]:
        for n, line in enumerate(row["lines"], 1):
            mark = {True: "H", None: "?", False: " "}[line["heading"]]
            print(f"{n:3d} {line['role'][0]}{mark}{line['level'] or ' '} {line['box']} {line['text']}")
