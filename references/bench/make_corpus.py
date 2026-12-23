"""Make the files that the speed baseline times. The same text every time, all of it invented.

    python references/bench/make_corpus.py DIR

- `text.pdf`: 60 dense pages with a text layer, which OCR cross-checks.
- `scan.pdf`: 20 such pages as a scanner gives them, 200 dots per inch and no text layer.
- `mixed/`: 200 files, 50 each of Word, Excel, HTML and Markdown, with no pictures.
- `search/`: an indexed folder of 50,000 chunks. It is made as the 0.6.0 timing made its own
  (`references/results/2026-12-08-serve-scale.md`): the chunk rows of a real index, that of
  `references/names/tuning` read with no OCR, copied under new ids. Only search uses it, so it holds the
  folder's files, the keyword index among them, and no `files/`.

`run.py` times them. Needs `pip install -e ".[test]"`.
"""

import argparse
import json
import random
import shutil
import tempfile
import uuid
from pathlib import Path

from docx import Document as Docx
from openpyxl import Workbook
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from ragnaroq import Config, folder, keyword, reference

TUNING = Path(__file__).parents[1] / "names" / "tuning"
PAGES, SCANS, FILES, CHUNKS = 60, 20, 200, 50_000
WORDS = (
    "the of and to in a is that for on with as by an at from this which or be are not have has any may shall "
    "must where under within before after between during office member record notice period account amount "
    "payment interest supply delivery contract licence register schedule section paragraph condition order "
    "report review measure station harbour garden library railway timber copper market season water energy "
    "district council company agent owner tenant builder carrier teacher student visitor resident material "
    "request approval refund charge balance deposit receipt statement quarter annual monthly written signed"
).split()


def sentence(chance: random.Random, words: int) -> str:
    """Plain running text with the figures, dates and references that documents carry."""
    said = [chance.choice(WORDS) for _ in range(words)]
    for _ in range(max(1, words // 12)):
        said[chance.randrange(words)] = chance.choice(
            (
                f"{chance.randrange(1, 28)} March 20{chance.randrange(10, 27)}",
                f"section {chance.randrange(2, 99)}",
                f"{chance.randrange(1000, 999_999):,}",
                f"{chance.randrange(1, 99)}.{chance.randrange(10, 99)}%",
            )
        )
    return " ".join(said).capitalize() + "."


def paragraph(chance: random.Random, sentences: int = 4) -> str:
    return " ".join(sentence(chance, chance.randrange(9, 22)) for _ in range(sentences))


def text_pdf(path: Path, pages: int, seed: str) -> None:
    """A4 pages of 48 full lines in Helvetica 10, each under a heading."""
    chance = random.Random(seed)
    page = canvas.Canvas(str(path), pagesize=A4, invariant=1)
    for number in range(1, pages + 1):
        page.setFont("Helvetica-Bold", 14)
        page.drawString(56, 790, f"{number}. {sentence(chance, 5)}")
        page.setFont("Helvetica", 10)
        row, line = 0, ""
        while row < 48:
            for word in sentence(chance, 14).split():
                if page.stringWidth(f"{line} {word}", "Helvetica", 10) > 480:
                    page.drawString(56, 766 - 15 * row, line)
                    row, line = row + 1, word
                    if row == 48:
                        break
                else:
                    line = f"{line} {word}".strip()
        page.showPage()
    page.save()


def word_file(path: Path, chance: random.Random) -> None:
    document = Docx()
    document.add_heading(sentence(chance, 6), 0)
    for _ in range(6):
        document.add_heading(sentence(chance, 5), 1)
        for _ in range(6):
            document.add_paragraph(paragraph(chance))
    table = document.add_table(rows=20, cols=4)
    for row in table.rows:
        for cell in row.cells:
            cell.text = f"{chance.choice(WORDS)} {chance.randrange(1000):,}"
    document.save(str(path))


def excel_file(path: Path, chance: random.Random) -> None:
    book = Workbook()
    for number in range(2):
        sheet = book.active if number == 0 else book.create_sheet()
        sheet.title = f"Sheet {number + 1}"
        sheet.append(["Item", "Office", "Date", "Amount", "Share"])
        for row in range(150):
            sheet.append(
                [
                    f"{chance.choice(WORDS)} {row}",
                    chance.choice(WORDS),
                    f"2026-{chance.randrange(1, 13):02}-{chance.randrange(1, 28):02}",
                    chance.randrange(1_000_000),
                    chance.random(),
                ]
            )
    book.save(str(path))


def html_file(path: Path, chance: random.Random) -> None:
    body = [f"<h1>{sentence(chance, 6)}</h1>"]
    for _ in range(8):
        body.append(f"<h2>{sentence(chance, 5)}</h2>")
        body += [f"<p>{paragraph(chance)}</p>" for _ in range(5)]
        body.append("<ul>" + "".join(f"<li>{sentence(chance, 9)}</li>" for _ in range(5)) + "</ul>")
    page = f"<!doctype html><html><head><title>Page</title></head><body>{''.join(body)}</body></html>"
    path.write_text(page, encoding="utf8")


def markdown_file(path: Path, chance: random.Random) -> None:
    parts = [f"# {sentence(chance, 6)}"]
    for _ in range(8):
        parts.append(f"## {sentence(chance, 5)}")
        parts += [paragraph(chance) for _ in range(5)]
        parts.append("\n".join(f"- {sentence(chance, 9)}" for _ in range(5)))
    path.write_text("\n\n".join(parts) + "\n", encoding="utf8")


def mixed(out: Path, files: int) -> None:
    kinds = (("docx", word_file), ("xlsx", excel_file), ("html", html_file), ("md", markdown_file))
    out.mkdir(parents=True)
    for number in range(files):
        suffix, make = kinds[number % len(kinds)]
        make(out / f"{number:03}.{suffix}", random.Random(f"mixed {number}"))


def searchable(out: Path, chunks: int) -> None:
    """An indexed folder of `chunks` chunks: the rows of the tuning folder's index, copied under new ids."""
    out.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as made:
        small = Path(made) / "tuning"
        shutil.copytree(TUNING, small)
        manifest = folder.index(small, Config(), engines=[]).manifest
        state = small / folder.STATE
        rows = [json.loads(line) for line in (state / "chunks.jsonl").read_text(encoding="utf8").splitlines()]
        owner = {chunk_id: entry for entry in manifest.files for chunk_id in entry.chunk_ids}
        held = out / folder.STATE
        held.mkdir()
        shutil.copy(state / "metadata.json", held)
        for entry in manifest.files:
            entry.chunk_ids = []
        with open(held / "chunks.jsonl", "w", encoding="utf8") as handle:
            lines = []
            for number in range(chunks):
                row = rows[number % len(rows)]
                old = row["id"]
                new = str(uuid.uuid5(uuid.UUID(old), str(number)))
                lines.append(
                    (owner[old].path, number, new, json.dumps({**row, "id": new}, ensure_ascii=False))
                )
            # the manifest lists the chunks of a file together, in the order `chunks.jsonl` has them
            order = {entry.path: place for place, entry in enumerate(manifest.files)}
            for path, _, new, line in sorted(lines, key=lambda each: (order[each[0]], each[1])):
                manifest.files[order[path]].chunk_ids.append(new)
                handle.write(line + "\n")
        (held / keyword.INDEX).mkdir()
        with open(held / "chunks.jsonl", "rb") as handle:
            keyword.write(handle, held / keyword.INDEX / keyword.NAME)
        (held / "manifest.json").write_text(manifest.model_dump_json(indent=2), encoding="utf8")


def make(
    out: Path, *, pages: int = PAGES, scans: int = SCANS, files: int = FILES, chunks: int = CHUNKS
) -> None:
    out.mkdir(parents=True)  # never into a folder that is there already
    text_pdf(out / "text.pdf", pages, "text")
    with tempfile.TemporaryDirectory() as made:
        source = Path(made) / "scan.pdf"
        text_pdf(source, scans, "scan")
        scanned, _ = reference.make(source, "clean", made)
        shutil.copy(scanned, out / "scan.pdf")
    mixed(out / "mixed", files)
    searchable(out / "search", chunks)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("dir", type=Path, help="A folder that does not exist yet")
    make(parser.parse_args().dir)
