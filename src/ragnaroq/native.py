"""Read the PDF's own text layer, with a source box for every line and table cell."""

import math
import re
import statistics
import unicodedata
from functools import lru_cache

from . import footnotes, forms, layout
from .anchors import pdf_anchor
from .config import Config
from .layout import BOLD
from .model import Box, Cell, Flag, Line, Page, Table

# A scan with a stamp: OCR finds at least so many characters that the text layer does not have, and at least so
# many times as many as it has. A picture under real text can seem to hold some.
PARTIAL_CHARACTERS, PARTIAL_TIMES = 200, 3
# How the name of a font says italic, as `BOLD` does for bold.
ITALIC = re.compile(r"italic|oblique|[-,](?:bd|blk|hv|md|lt|cn)*(?:it|obl)$", re.IGNORECASE)
MARK = re.compile(r"(\(?(?:[A-Za-z]|[ivxlcIVXLC]{1,5}|[\d.]{1,10})[.)])\s+\S")
SMALL_CAPITALS = 0.65  # the small ones are at least this part of the size of the large ones
NEAR_LINES = 6  # how many lines above and below show how wide a column is
WORD_SPACE = 0.15  # the white between two words, at least, as a part of the type size


def pixels(page, dpi: int) -> float:
    """How many pixels the page has when it is drawn at `dpi`."""
    return (float(page.width) * dpi / 72) * (float(page.height) * dpi / 72)


def fitting_dpi(page, dpi: int, max_pixels: int) -> int:
    """The resolution to draw the page at: `dpi`, or the largest whole number below it that gives at most
    `max_pixels`, which is 0 for a page too large for any."""
    if pixels(page, dpi) <= max_pixels:
        return dpi
    fits = int(dpi * math.sqrt(max_pixels / pixels(page, dpi)))
    while pixels(page, fits) > max_pixels:  # one off at most, where the square root was rounded
        fits -= 1
    while pixels(page, fits + 1) <= max_pixels:
        fits += 1
    return fits


def render(page, dpi: int, max_pixels: int):
    """Page image for OCR and blank detection, without the values of form fields that are read as lines. `page` is
    a pdfplumber page."""
    if pixels(page, dpi) > max_pixels:
        raise ValueError("Render exceeds the pixel budget")
    drawn = forms.drawing(page, dpi) or page.to_image(resolution=dpi, antialias=True).original
    return drawn.convert("RGB")


def source_dpi(page) -> float | None:
    """The resolution of the largest image on the page, in dots per inch as it is
    drawn: for a scan, how much detail the scanner captured. None if no image."""
    best, area = None, 0.0
    for image in page.images:
        width_pt = float(image["x1"]) - float(image["x0"])
        height_pt = float(image["bottom"]) - float(image["top"])
        pixels = image.get("srcsize") or (0, 0)
        if width_pt <= 0 or height_pt <= 0 or not pixels[0] or not pixels[1]:
            continue
        if width_pt * height_pt > area:
            area = width_pt * height_pt
            best = min(pixels[0] / (width_pt / 72), pixels[1] / (height_pt / 72))
    return best


def is_image_backed(page: Page) -> bool:
    """Whether the page has a text layer over an image of its own size."""
    return any(flag.rule == "native.image-backed" for flag in page.flags)


def may_be_stamped(page: Page) -> bool:
    """Whether the page may be a scan whose text layer is only a stamp. The cross-check shows whether it is one
    (`pipeline._checked`). Its image is then the text that is kept, so it is drawn as large as a scan's."""
    return is_image_backed(page) and page.metrics["native_characters"] < PARTIAL_CHARACTERS


def visible(page):
    """The part of the page a PDF viewer shows: the crop box, not the whole sheet.

    Returns the page restricted to that area and the number of characters that lie
    outside it. Line boxes are then measured from the visible area's top-left, which
    is where every viewer draws the page from. A crop box without a size, or beside the sheet, hides nothing.
    """
    corners, crop = page.page_obj.mediabox, page.page_obj.cropbox
    sheet = *sorted(corners[::2]), *sorted(corners[1::2])
    page.page_obj.mediabox = sheet = sheet[0], sheet[2], sheet[1], sheet[3]
    x0, x1 = (min(max(x, sheet[0]), sheet[2]) for x in sorted(crop[::2]))
    y0, y1 = (min(max(y, sheet[1]), sheet[3]) for y in sorted(crop[1::2]))
    whole = (x0, y0, x1, y1) == tuple(sheet) or x0 == x1 or y0 == y1
    page.cropbox = page.mediabox if whole else forms.on_sheet(page, (x0, y0, x1, y1))
    if whole:
        return page, 0
    inside = page.crop(page.cropbox, relative=False, strict=False)
    return inside, len(page.chars) - len(inside.chars)


# A cell holds running text when it has at least this many words (whitespace-separated, with a letter).
# Measured on CUAD contracts: prose set in a grid had cells of 18 words or more; the longest cell of a
# signature block, a form or a fragment of a chart that held one entry a row had 11.
SENTENCE_WORDS = 12


def _words(text: str) -> int:
    return sum(1 for token in text.split() if any(char.isalpha() for char in token))


def is_table(matrix: list[list[str | None]]) -> bool:
    """Whether a ruled region pdfplumber found is a table: text set in columns.

    A region of one column is a box, not a table. Contracts filed as HTML and turned into PDF (SEC EDGAR's)
    draw the page's background as one box taller than the page and each rule as a thin box, so a page of
    running text comes back as a one-column table. A region where no row holds text in two cells, and at
    least half of the text is in cells of running text, is prose set in a grid. Anything else is kept: a
    grid with text side by side, and one whose entries stand one to a row but are short (a signature
    block, a form, a fragment of a chart), or empty (a form to fill in).
    """
    if max((len(row) for row in matrix), default=0) < 2:
        return False
    if any(sum(1 for cell in row if cell and cell.strip()) >= 2 for row in matrix):
        return True
    filled = [cell for row in matrix for cell in row if cell and cell.strip()]
    running = sum(len(cell) for cell in filled if _words(cell) >= SENTENCE_WORDS)
    return not filled or running * 2 < sum(len(cell) for cell in filled)


def dark_fraction(image) -> float:
    thumb = image.convert("L")
    thumb.thumbnail((256, 256))
    histogram = thumb.histogram()
    return sum(histogram[:240]) / max(1, sum(histogram))


def text_of(page, ruled: list[layout.Box]) -> tuple[list[dict], list[layout.Grid]]:
    """The page's lines in reading order, and the tables among them that have no ruled lines. The lines are those
    pdfplumber finds: on the whole page when it is one column, and in each region by itself when it is not.
    `ruled` are the boxes of its ruled tables."""
    rules = {
        (edge["x0"], edge["top"], edge["x1"], edge["bottom"])
        for edge in page.edges
        if edge["orientation"] == "h"
    }
    regions = layout.regions(page.chars, ruled, sorted(rules))
    grids = [grid for region in regions for grid in layout.grids(region)]
    if len(regions) == 1:
        return page.extract_text_lines(return_chars=True), grids
    from pdfplumber.utils.text import chars_to_textmap

    return [line for region in regions for line in chars_to_textmap(region.chars).extract_text_lines()], grids


def mark_footnotes(lines: list[dict]) -> int:
    """Write the raised digits of the lines as superscript digits, and say how many there are. Their characters
    change with them, so a table cell that is put together from the same ones holds them too."""
    count = 0
    for line in lines:
        line["text"], raised = footnotes.marked(line["text"], line["chars"])
        for char in raised:
            char["text"] = char["text"].translate(footnotes.RAISED)
        count += len(raised)
    return count


@lru_cache(maxsize=4096)  # asked for every character of a page, and a page has a few fonts
def _says(look: re.Pattern, font: str) -> bool:
    return bool(look.search(font))


def _split(chars: list[dict]) -> list[list[dict]]:
    """The words of a line's characters, which hold no blanks."""
    words: list[list[dict]] = []
    for char in chars:
        if words and char["x0"] - words[-1][-1]["x1"] <= WORD_SPACE * float(char.get("size") or 0):
            words[-1].append(char)
        else:
            words.append([char])
    return words


def is_set_in(look: re.Pattern, chars: list[dict]) -> bool:
    """Whether every word is set in bold, or in italic: most of its letters are, since one can have a font of its
    own. Words without letters, such as numbers, count only where there are no others."""
    words = [[char for char in word if char["text"].isalpha()] for word in _split(chars)]
    words = [word for word in words if word] or [chars]
    return bool(chars) and all(
        2 * sum(_says(look, str(char.get("fontname", ""))) for char in word) > len(word) for word in words
    )


def lines_set_in(look: re.Pattern, found: list[dict]) -> list[bool]:
    """For each line, whether all of it is set in bold, or in italic. The label at the start of a text is no line
    of its own, even where it is longer than one and ends within the next."""
    whole = [is_set_in(look, line["chars"][_mark_length(line["text"]) :]) for line in found]
    for n in range(len(found) - 2, -1, -1):  # from below, since a label can have several lines
        if whole[n] and not whole[n + 1] and _goes_on(look, found, n):
            whole[n] = False
    return whole


def _type_size(chars: list[dict]) -> float | None:
    """The type size of a line: the usual one of its characters. In small capitals that is the size of the large
    ones, with which its words start: not the first word alone, whose letter may only be raised."""
    sizes = [float(c["size"]) for c in chars if c.get("size")]
    if not sizes:
        return None
    usual = statistics.median(sizes)
    letters = [c for c in chars if c["text"].isalpha() and c.get("size")]
    if letters and all(c["text"].isupper() for c in letters):
        largest = max(float(c["size"]) for c in letters)
        starts = {id(word[0]) for word in _split(chars)}
        large = [id(c) in starts for c in letters if float(c["size"]) == largest]
        is_usual = 2 * sum(large) > len(large) and (sum(large) > 1 or len(starts) == 1)
        if usual < largest <= usual / SMALL_CAPITALS and is_usual:
            usual = largest
    return round(usual, 2)


def _mark_length(text: str) -> int:
    """How many characters the mark at the start of an item or a heading has ("C.", "(ii)"), if another word follows:
    it often has type of its own."""
    mark = MARK.match(text.lstrip())
    return len(mark[1]) if mark else 0


def _goes_on(look: re.Pattern, found: list[dict], n: int) -> bool:
    """Whether a label goes on from line `n` in the next one: that starts in the same type, with a word that had no
    room at the end of this line."""
    line, after = found[n], found[n + 1]
    word, last = _split(after["chars"])[0], line["chars"][-1]
    if (
        after["top"] <= line["top"]
        or abs(float(word[0].get("size") or 0) - float(last.get("size") or 0)) > 0.5
    ):
        return False
    near = found[max(0, n - NEAR_LINES) : n + NEAR_LINES + 2]
    right = max(other["x1"] for other in near if other["x0"] < line["x1"] and line["x0"] < other["x1"])
    return is_set_in(look, word) and line["x1"] + word[-1]["x1"] - word[0]["x0"] > right


def read_page(page, number: int, config: Config) -> Page:
    width, height = float(page.width), float(page.height)
    origin_x, origin_y = page.bbox[0], page.bbox[1]
    flags: list[Flag] = []
    overflow = False

    def box(x0, top, x1, bottom) -> Box:
        nonlocal overflow
        x0, top, x1, bottom = x0 - origin_x, top - origin_y, x1 - origin_x, bottom - origin_y
        if x0 < -1 or top < -1 or x1 > width + 1 or bottom > height + 1:
            overflow = True
        (x0, x1), (top, bottom) = (
            (min(max(0.0, low), most), min(max(0.0, high), most))
            for low, high, most in ((x0, x1, width), (top, bottom, height))
        )
        return Box(x0=x0, top=top, x1=x1, bottom=bottom)

    ruled = [(found, matrix) for found in page.find_tables() if is_table(matrix := found.extract())]
    found_lines, grids = text_of(page, [found.bbox for found, _ in ruled])
    raised = mark_footnotes(found_lines)
    if raised:
        flags.append(
            Flag(
                rule="text.superscript",
                severity="review",
                message=f"{raised} raised digit{'s' if raised > 1 else ''} on this page, such as footnote marks. "
                "They are written as superscript digits, apart from the number or word before them.",
            )
        )
        ruled = [(found, found.extract()) for found, _ in ruled]

    tables: list[Table] = []
    for found, matrix in ruled:
        rows, columns = len(matrix), max(len(row) for row in matrix)
        cells = []
        for r, row in enumerate(found.rows):
            for c in range(columns):
                region = row.cells[c] if c < len(row.cells) else None
                cells.append(
                    Cell(
                        row=r,
                        column=c,
                        text=matrix[r][c] if c < len(matrix[r]) else None,
                        box=box(*region) if region else None,
                    )
                )
        tables.append(
            Table(id="", page=number, box=box(*found.bbox), rows=rows, columns=columns, cells=cells)
        )

    if grids:
        from pdfplumber.utils.geometry import objects_to_bbox
        from pdfplumber.utils.text import extract_text
    in_grid: dict[int, Table] = {}  # the table without ruled lines that a character stands in
    for grid in grids:
        cells = [
            Cell(
                row=r,
                column=c,
                # A row is one line, and what hangs below it a part of its word: "CO2".
                text=extract_text(chars, y_tolerance=height) if chars else None,
                box=box(*objects_to_bbox(chars)) if chars else None,
            )
            for r, row in enumerate(grid.rows)
            for c, chars in enumerate(row)
        ]
        bounds = box(*objects_to_bbox([char for row in grid.rows for chars in row for char in chars]))
        rows, columns = len(grid.rows), len(grid.rows[0])
        tables.append(
            Table(id="", page=number, box=bounds, rows=rows, columns=columns, cells=cells, borderless=True)
        )
        in_grid.update((id(char), tables[-1]) for row in grid.rows for chars in row for char in chars)
    if grids:
        tables.sort(key=lambda table: table.box.top)
    for place, table in enumerate(tables, start=1):
        table.id = f"p{number}-t{place}"

    lines: list[Line] = []
    bold, italic = lines_set_in(BOLD, found_lines), lines_set_in(ITALIC, found_lines)
    for order, found in enumerate(found_lines):
        chars = found["chars"]
        line_box = box(found["x0"], found["top"], found["x1"], found["bottom"])
        middle_x, middle_y = (line_box.x0 + line_box.x1) / 2, (line_box.top + line_box.bottom) / 2
        inside = [
            t for t in tables if t.box.x0 <= middle_x <= t.box.x1 and t.box.top <= middle_y <= t.box.bottom
        ]
        table = next((t for t in inside if not t.borderless), None)
        said = [in_grid.get(id(char)) for char in chars if layout.is_cell(char)]
        if table is None and all(t is said[0] for t in said):
            # Only the cells of a table are written: a line that is not all in them stays one of the text.
            table = said[0] if said else next(iter(inside), None)
        lines.append(
            Line(
                id=f"p{number}-l{order + 1}",
                page=number,
                order=order,
                box=line_box,
                anchor=pdf_anchor(number, line_box.x0, line_box.top, line_box.x1, line_box.bottom),
                raw=found["text"],
                text=unicodedata.normalize("NFC", found["text"]),
                source="native",
                font_size=_type_size(chars),
                bold=bold[order],
                italic=italic[order],
                role="table" if table else "body",
                table_id=table.id if table else None,
            )
        )

    image_area = sum(
        max(0.0, min(width, i["x1"] - origin_x) - max(0.0, i["x0"] - origin_x))
        * max(0.0, min(height, i["bottom"] - origin_y) - max(0.0, i["top"] - origin_y))
        for i in page.images
    )
    image_fraction = min(1.0, image_area / (width * height))
    characters = sum(len(line.text.strip()) for line in lines)
    metrics = {
        "native_characters": float(characters),
        "image_fraction": round(image_fraction, 4),
        "tables": float(len(tables)),
    }
    if overflow:
        flags.append(
            Flag(
                rule="geometry.out-of-bounds",
                severity="review",
                message="Some text lies outside the visible page; boxes were clipped to the page.",
            )
        )
    if characters >= config.min_native_chars:
        kind = "native"
        if image_fraction > 0.5:
            flags.append(
                Flag(
                    rule="native.image-backed",
                    severity="review",
                    message="The text layer sits over a page-sized image and may be an old OCR "
                    "layer. It is only trusted when an independent reading agrees.",
                )
            )
    else:
        kind = "scanned"
        if dpi := fitting_dpi(page, 72, config.max_render_pixels):
            dark = dark_fraction(render(page, dpi, config.max_render_pixels))
            metrics["dark_fraction"] = round(dark, 6)
            kind = "blank" if dark < config.blank_dark_fraction else "scanned"
        lines, tables = [], []
    lines = forms.placed(lines, found_lines, page, number, tables, flags)
    if kind == "blank" and lines:
        kind = "native"  # nothing is printed on it, but it was filled in
    return Page(
        number=number,
        width=width,
        height=height,
        rotation=int(page.rotation or 0),
        kind=kind,
        lines=lines,
        tables=tables,
        flags=flags,
        metrics=metrics,
    )
