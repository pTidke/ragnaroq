"""Draw the labelled pages of a set with the box and the number of every line on them, to check them by eye.

Run with:  python references/layout/look.py SET OUT [PDF ...]

Green is body text, orange a table, purple a note and grey furniture. A heading is red, and one that could be
either is pink. The numbers run in the order of the labels.
"""

import sys
from pathlib import Path

import pypdfium2
from PIL import ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))

import labels  # noqa: E402

COLOURS = {"body": "#1a7f37", "table": "#d4700a", "note": "#7d3fc4", "furniture": "#8a8a8a"}
SCALE = 2.0


def draw(folder: Path, row: dict):
    """The page of one row of labels as an image, its lines numbered."""
    document = pypdfium2.PdfDocument(folder / row["file"])
    try:
        image = document[row["page"] - 1].render(scale=SCALE).to_pil().convert("RGB")
    finally:
        document.close()
    pen, font = ImageDraw.Draw(image), ImageFont.load_default(size=11)
    for number, line in enumerate(row["lines"], start=1):
        colour = {True: "#d1242f", None: "#e85aad"}.get(line["heading"], COLOURS[line["role"]])
        x0, top, x1, bottom = (edge * SCALE for edge in line["box"])
        pen.rectangle((x0, top, x1, bottom), outline=colour)
        pen.text((x0 - 3, (top + bottom) / 2), str(number), fill=colour, font=font, anchor="rm")
    return image


def main(folder: str, out: str, *files: str) -> None:
    Path(out).mkdir(parents=True, exist_ok=True)
    for row in labels.load(Path(folder)):
        if not files or row["file"] in files:
            name = f"{Path(row['file']).stem}-{row['page']}.png"
            draw(Path(folder), row).save(Path(out) / name)
            print(Path(out) / name, len(row["lines"]), "lines")


if __name__ == "__main__":
    main(*sys.argv[1:])
