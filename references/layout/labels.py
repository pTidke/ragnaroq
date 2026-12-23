"""What the scripts of this folder share: how a labelled line is written, and the file that holds the labels.

README.md beside this file says what each field means.
"""

import hashlib
import json
from pathlib import Path

LABELS = "labels.jsonl"


def line(text: str, box, role: str = "body", heading: bool | None = False, level: int = 0) -> dict:
    """One printed line; `box` is x0, top, x1, bottom in points from the top left of the page as shown."""
    return {
        "text": text,
        "box": [round(float(edge), 1) for edge in box],
        "role": role,
        "heading": heading,
        "level": level,
    }


def page(file: str, data: bytes, number: int, kind: str, layout: str, source: str, lines: list[dict]) -> dict:
    """One page of the PDF `file`, whose bytes are `data`."""
    return {
        "file": file,
        "sha256": hashlib.sha256(data).hexdigest(),
        "page": number,
        "kind": kind,
        "layout": layout,
        "source": source,
        "lines": lines,
    }


def load(folder: Path) -> list[dict]:
    path = Path(folder) / LABELS
    return (
        [json.loads(row) for row in path.read_text(encoding="utf8").split("\n") if row]
        if path.exists()
        else []
    )


def save(folder: Path, kind: str, rows: list[dict]) -> None:
    """Put the pages of one kind into the folder's labels, in place of those of that kind it had."""
    rows = [row for row in load(folder) if row["kind"] != kind] + rows
    rows.sort(key=lambda row: (row["kind"], row["file"], row["page"]))
    text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    (Path(folder) / LABELS).write_text(text, encoding="utf8")
