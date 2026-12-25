"""Make references/signs: a small file for each format that can set a number above or below the line.

Run with:  python references/make_signs_folder.py

Word, PowerPoint, Excel, HTML and Markdown, each with numbers that are raised and lowered. The Word file and
the slide also hold Word's hyphen that never breaks and text in fonts with codes of their own: Symbol and
Wingdings. Every file holds fixed, made-up content, and every date in it is fixed, so that the same versions of
python-docx, python-pptx and openpyxl write the same bytes again.

Each `<file>.expected.jsonl` is written here by hand, as `references/make_demo_folder.py` says of its own:
from what the file shows as a careful person would read it, never from a reader's output. The anchors are
those of that script. The files are beside the demo folder and not in it, because tests count the files of the
demo folder and compare them with what earlier versions read.
"""

import json
import re
from pathlib import Path

from docx import Document as Docx
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from make_demo_folder import FIXED, rezip
from openpyxl import Workbook
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont
from pptx import Presentation

SIGNS = Path(__file__).parent / "signs"


def write(name: str, text: str) -> None:
    (SIGNS / name).write_bytes(text.encode("utf8"))


def keyfile(name: str, items: list[dict]) -> None:
    text = "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items)
    (SIGNS / f"{name}.expected.jsonl").write_text(text, encoding="utf8")


def _run(paragraph, text: str, *, set_as: str = "", font: str = ""):
    """A run of a Word paragraph, raised or lowered (`set_as`) or in a font."""
    run = paragraph.add_run(text)
    if set_as or font:
        properties = run._r.get_or_add_rPr()
        if font:
            fonts = OxmlElement("w:rFonts")
            for slot in ("ascii", "hAnsi"):
                fonts.set(qn(f"w:{slot}"), font)
            properties.append(fonts)
        if set_as:
            align = OxmlElement("w:vertAlign")
            align.set(qn("w:val"), set_as)
            properties.append(align)
    return run


def main() -> None:
    """A file for each format that says how a number is set. Each key gives the line as a person reads it off
    the page: `≤` where the file holds `£` in the font Symbol. A sign of Wingdings has no text in its key, only
    the flag that its line must carry: a person sees a tick there, and the reader does not know the font."""
    SIGNS.mkdir(parents=True, exist_ok=True)
    doc = Docx()
    props = doc.core_properties
    props.created = props.modified = FIXED
    props.author = props.last_modified_by = "Demo"
    doc.add_heading("Notes on Rates", 1)  # 1
    hyphen = doc.add_paragraph("For FY 2024")  # 2: Word's hyphen that never breaks, and a raised number
    hyphen.runs[0]._r.append(OxmlElement("w:noBreakHyphen"))
    _run(hyphen, "25 the limit is 5,000")
    _run(hyphen, "1", set_as="superscript")
    _run(hyphen, " rupees.")
    times = doc.add_paragraph("The cap is 1.2 ")  # 3: a symbol that Word takes from Symbol by its code
    symbol = OxmlElement("w:sym")
    symbol.set(qn("w:font"), "Symbol")
    symbol.set(qn("w:char"), "F0B4")
    times.add_run()._r.append(symbol)
    _run(times, " 10")
    _run(times, "6", set_as="superscript")
    _run(times, " rupees.")
    typed = doc.add_paragraph("Income ")  # 4: typed as a pound sign, set in Symbol, shown as ≤
    _run(typed, "£", font="Symbol")
    _run(typed, " 7 lakh pays no tax.")
    fraction = doc.add_paragraph("Interest runs for 2")  # 5: two and a half, its halves set up and down
    _run(fraction, "1", set_as="superscript")
    _run(fraction, "⁄")
    _run(fraction, "2", set_as="subscript")
    _run(fraction, " years.")
    lowered = doc.add_paragraph("A doubling takes log")  # 6
    _run(lowered, "2", set_as="subscript")
    _run(lowered, "8 = 3 periods.")
    tick = doc.add_paragraph()  # 7: a tick of Wingdings, typed as ü
    _run(tick, "ü", font="Wingdings")
    _run(tick, " Filed on time")
    path = SIGNS / "signs.docx"
    doc.save(path)
    rezip(path)

    def docx_line(paragraph, text=None, **more):
        return {
            "anchor": {"type": "docx", "paragraph": paragraph},
            **({"text": text} if text else {}),
            **more,
        }

    keyfile(
        "signs.docx",
        [
            docx_line(1, "Notes on Rates"),
            docx_line(2, "For FY 2024-25 the limit is 5,000¹ rupees."),
            docx_line(3, "The cap is 1.2 × 10⁶ rupees."),
            docx_line(4, "Income ≤ 7 lakh pays no tax."),
            docx_line(5, "Interest runs for 2¹⁄₂ years."),
            docx_line(6, "A doubling takes log₂8 = 3 periods."),
            docx_line(7, flag="docx.symbol"),
        ],
    )

    deck = Presentation()
    props = deck.core_properties
    props.created = props.modified = FIXED
    props.author = props.last_modified_by = "Demo"
    slide = deck.slides.add_slide(deck.slide_layouts[1])
    slide.shapes.title.name = "Title 1"
    slide.shapes.title.text = "Notes on Rates"
    body = slide.placeholders[1]
    body.name = "Content 2"

    def part(paragraph, text, baseline=0, font=""):
        run = paragraph.add_run()
        run.text = text
        if baseline:
            run._r.get_or_add_rPr().set("baseline", str(baseline))
        if font:
            run.font.name = font

    first = body.text_frame.paragraphs[0]  # 0: a raised number
    part(first, "The limit is 5,000")
    part(first, "1", baseline=30000)
    part(first, " rupees")
    second = body.text_frame.add_paragraph()  # 1: typed as a pound sign, set in Symbol
    part(second, "Income ")
    part(second, "£", font="Symbol")
    part(second, " 7 lakh pays no tax")
    third = body.text_frame.add_paragraph()  # 2: a lowered number
    part(third, "A doubling takes log")
    part(third, "2", baseline=-25000)
    part(third, "8 = 3 periods")
    fourth = body.text_frame.add_paragraph()  # 3: a tick of Wingdings
    part(fourth, "ü", font="Wingdings")
    part(fourth, " Filed on time")
    path = SIGNS / "signs.pptx"
    deck.save(path)
    rezip(path)

    def slide_line(shape, paragraph, text=None, **more):
        anchor = {"type": "pptx", "slide": 1, "shape": shape, "paragraph": paragraph}
        return {"anchor": anchor, **({"text": text} if text else {}), **more}

    keyfile(
        "signs.pptx",
        [
            slide_line("Title 1", 0, "Notes on Rates"),
            slide_line("Content 2", 0, "The limit is 5,000¹ rupees"),
            slide_line("Content 2", 1, "Income ≤ 7 lakh pays no tax"),
            slide_line("Content 2", 2, "A doubling takes log₂8 = 3 periods"),
            slide_line("Content 2", 3, flag="pptx.symbol"),
        ],
    )

    up, down = InlineFont(vertAlign="superscript"), InlineFont(vertAlign="subscript")
    wb = Workbook()
    ws = wb.active
    ws.title = "Notes"
    ws["A1"] = CellRichText("The limit is 5,000", TextBlock(up, "1"), " rupees")
    ws["A2"] = CellRichText("Interest runs for 2", TextBlock(up, "1"), "⁄", TextBlock(down, "2"), " years")
    ws["A3"] = CellRichText("A doubling takes log", TextBlock(down, "2"), "8 = 3 periods")
    wb.properties.creator = wb.properties.lastModifiedBy = "Demo"
    wb.properties.created = wb.properties.modified = FIXED
    path = SIGNS / "signs.xlsx"
    wb.save(path)

    def saved_then(name: str, data: bytes) -> bytes:
        """openpyxl writes the time of saving, whatever it was given."""
        if name != "docProps/core.xml":
            return data
        stamp = FIXED.strftime("%Y-%m-%dT%H:%M:%SZ").encode()
        data, count = re.subn(rb"(<dcterms:modified[^>]*>)[^<]*", lambda found: found.group(1) + stamp, data)
        assert count == 1, data
        return data

    rezip(path, saved_then)

    def cell(name, text):
        return {"anchor": {"type": "xlsx", "sheet": "Notes", "cell": name}, "text": text}

    keyfile(
        "signs.xlsx",
        [
            cell("A1", "The limit is 5,000¹ rupees"),
            cell("A2", "Interest runs for 2¹⁄₂ years"),
            cell("A3", "A doubling takes log₂8 = 3 periods"),
        ],
    )

    write(
        "signs.html",
        "<!DOCTYPE html>\n"
        '<html><head><meta charset="utf-8"><title>Notes on Rates</title></head>\n'
        "<body>\n"
        "<h1>Notes on Rates</h1>\n"
        "<p>The limit is 5,000<sup>1</sup> rupees.</p>\n"
        "<p>Interest runs for 2<sup>1</sup>&frasl;<sub>2</sub> years.</p>\n"
        "<p>A doubling takes log<sub>2</sub>8 = 3 periods.</p>\n"
        "</body></html>\n",
    )

    def html_line(path, text):
        return {"anchor": {"type": "html", "path": path}, "text": text}

    keyfile(
        "signs.html",
        [
            html_line("/html/body/h1", "Notes on Rates"),
            html_line("/html/body/p[1]", "The limit is 5,000¹ rupees."),
            html_line("/html/body/p[2]", "Interest runs for 2¹⁄₂ years."),
            html_line("/html/body/p[3]", "A doubling takes log₂8 = 3 periods."),
        ],
    )

    write(
        "signs.md",
        "# Notes on Rates\n\n"
        "The limit is 5,000<sup>1</sup> rupees.\n\n"
        "A doubling takes log<sub>2</sub>8 = 3 periods.\n",
    )

    def md_line(number, text):
        return {"anchor": {"type": "md", "lines": [number, number]}, "text": text}

    keyfile(
        "signs.md",
        [
            md_line(1, "Notes on Rates"),
            md_line(3, "The limit is 5,000¹ rupees."),
            md_line(5, "A doubling takes log₂8 = 3 periods."),
        ],
    )


if __name__ == "__main__":
    main()
