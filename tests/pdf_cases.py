"""PDFs of the layouts that real documents have and the reference sets do not, each made by a function that
returns the file's bytes. `tests/test_pdf_layout.py` says how each should read.

Every text is invented. The files are made without a clock or a random number, so the same call always gives
the same bytes.
"""

import io
from collections.abc import Callable, Sequence
from unittest.mock import patch

from PIL import Image, ImageDraw
from reportlab.lib import colors
from reportlab.lib.pagesizes import A3, A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from reportlab.platypus import Table, TableStyle

LEFT = (
    "The harbour master keeps a register of",
    "every vessel that enters the basin.",
    "Each entry names the owner and the berth.",
    "Fees fall due on the last day of the month.",
    "A vessel that leaves early pays in full.",
    "The register is open to the public.",
)
RIGHT = (
    "Repairs to the quay begin in the spring.",
    "The north wall is closed until they end.",
    "Fishing boats move to the outer basin.",
    "The crane is inspected every two years.",
    "Its last inspection found no fault.",
    "The next one is planned for the autumn.",
)
FULL = (
    "The council met on Tuesday to agree the plan for the harbour and its three basins.",
    "Members asked for a longer notice period before any berth is closed to visitors.",
    "The clerk will write to every owner and publish the answer on the notice board.",
)


def _made(draw: Callable[[canvas.Canvas], None], size=A4) -> bytes:
    out = io.BytesIO()
    page = canvas.Canvas(out, pagesize=size, invariant=1)
    draw(page)
    page.save()
    return out.getvalue()


def _lines(
    page, texts: Sequence[str], x: float, y: float, step: float = 14, font="Helvetica", size=10
) -> float:
    """Draw `texts` downwards from `y`, and give the next `y`."""
    page.setFont(font, size)
    for text in texts:
        page.drawString(x, y, text)
        y -= step
    return y


# ---- columns


def two_columns(kind: str = "aligned") -> bytes:
    """Two columns of six lines. `aligned`: the lines share their baselines; `offset`: the right column stands
    half a line lower; `wide_gutter`: 90 points of white between them, where `aligned` has 30."""
    shift = {"aligned": 0, "offset": 7, "wide_gutter": 0}[kind]
    right = {"aligned": 310, "offset": 310, "wide_gutter": 370}[kind]

    def draw(page):
        _lines(page, LEFT, 56, 760)
        _lines(page, RIGHT, right, 760 - shift)

    return _made(draw)


def two_columns_with_table() -> bytes:
    """Two columns above a ruled table that is as wide as both."""

    def draw(page):
        _lines(page, LEFT, 56, 760)
        _lines(page, RIGHT, 310, 760)
        _ruled(page, [["Basin", "Berths", "Depth"], ["North", "42", "6 m"], ["South", "18", "4 m"]], 56, 600)

    return _made(draw)


NOTES = (
    "The office opens at eight",
    "and closes at five.",
    "It is shut on Sundays",
    "and on every public holiday.",
    "Ring the bell at night.",
)


def sidebar() -> bytes:
    """A body of six lines with a narrow box of notes beside it, set smaller and on other baselines."""

    def draw(page):
        _lines(page, LEFT, 56, 760)
        page.rect(400, 670, 140, 104)
        _lines(page, NOTES, 410, 755, step=16, size=8)

    return _made(draw)


# ---- what repeats on every page


CHAPTERS = ("Berths", "Fees", "Repairs", "Notices")
TITLE = "Rules for the use of the harbour"


def running_headers(kind: str = "same") -> bytes:
    """Four pages, each with a header, a footer with the page's number, and four lines of which the last
    runs on to the next page. The header is the same on every page (`same`), alternates (`odd_even`), or
    names the page's chapter (`chapter_titles`). The first page also has a title of its own."""

    def header(number: int) -> str:
        if kind == "same":
            return "Harbour Rules 2026"
        if kind == "odd_even":
            return "Harbour Rules 2026" if number % 2 else "Issued by the Harbour Council"
        return f"Harbour Rules 2026: {CHAPTERS[number - 1]}"

    def draw(page):
        for number in range(1, 5):
            page.setFont("Helvetica", 8)
            page.drawString(56, 810, header(number))
            page.drawCentredString(297, 30, f"Page {number} of 4")
            if number == 1:
                _lines(page, (TITLE,), 56, 770, font="Helvetica-Bold", size=16)
            _lines(page, (LEFT[1], *(f"{line} See rule {number}." for line in LEFT[2:4]), LEFT[0]), 56, 700)
            page.showPage()

    return _made(draw)


def slides() -> bytes:
    """A slide deck saved as a PDF: titles that all stand at one height, and are all different."""

    def draw(page):
        for name, line in zip(CHAPTERS, RIGHT, strict=False):
            _lines(page, (name,), 56, 480, font="Helvetica-Bold", size=28)
            _lines(page, (line,), 56, 400, size=18)
            page.showPage()

    return _made(draw, (A4[1], A4[0]))


# ---- words and marks


def hyphenated() -> bytes:
    """Four words broken at the end of a line. Two are written whole further down; two have a hyphen of
    their own."""
    texts = (
        "The register holds personal infor-",
        "mation about each owner. The reconcili-",
        "ation of the fees is a well-",
        "known duty of the clerk. Non-",
        "refundable fees are kept apart.",
        "The information and the reconciliation are open to the public.",
    )
    return _made(lambda page: _lines(page, texts, 56, 760))


def superscripts() -> bytes:
    """Footnote marks raised after a year and after an amount, and their two notes."""

    def marked(page, y: float, before: str, mark: str, after: str) -> None:
        page.setFont("Helvetica", 10)
        page.drawString(56, y, before)
        end = 56 + page.stringWidth(before, "Helvetica", 10)
        page.setFont("Helvetica", 6)
        page.drawString(end, y + 4, mark)
        page.setFont("Helvetica", 10)
        page.drawString(end + 7, y, after)

    def draw(page):
        marked(page, 760, "The fee was last changed in 2024", "4", "by the council.")
        marked(page, 744, "It is now 1,250", "3", "for each berth.")
        _lines(page, ("3 Set by the council in 2025.", "4 At its meeting in March."), 56, 80, size=8)

    return _made(draw)


# ---- headings


NUMBERED = ("1. Berths", "2. Fees", "2.1 Late payment")
CAPITALS = ("BERTHS AND MOORING", "FEES AND CHARGES", "LATE PAYMENT")
BOLD = (
    "Every owner must sign the register before the vessel is moored",
    "and must show its papers to the harbour master.",
)


def headings(kind: str = "numbered") -> bytes:
    """Headings that are easy to miss, or text that only looks like one. `numbered`: "2.1 Late payment" in
    the type of the body, on a line of its own; `capitals`: BERTHS AND MOORING in the type of the body; `bold_sentence`:
    a sentence of two lines set in bold; `pull_quote`: words of the body repeated large in the middle."""

    def draw(page):
        y = 760
        if kind == "bold_sentence":
            y = _lines(page, LEFT[:2], 56, y)
            y = _lines(page, BOLD, 56, y, font="Helvetica-Bold")
            _lines(page, LEFT[2:], 56, y)
            return
        if kind == "pull_quote":
            y = _lines(page, LEFT[:3], 56, y)
            y = _lines(
                page, ("Fees fall due on the last day",), 56, y - 14, font="Helvetica-Oblique", size=16
            )
            _lines(page, LEFT[3:], 56, y - 14)
            return
        names = {"numbered": NUMBERED, "capitals": CAPITALS}[kind]
        for name, body in zip(names, (LEFT[:2], LEFT[2:4], LEFT[4:]), strict=True):
            y = _lines(page, (name,), 56, y - 14)
            y = _lines(page, body, 56, y - 6)

    return _made(draw)


# ---- a text layer that is not what the page shows


def wrong_character_map() -> bytes:
    """A page that shows LEFT and whose text layer says something else: the font draws the right letters, and
    its character map gives the next letter of the alphabet for each, as a broken map does."""
    from reportlab.pdfbase import pdfmetrics, ttfonts

    def shifted(code: int) -> int:
        return code + 1 if chr(code).isascii() and chr(code).isalpha() and chr(code) not in "zZ" else code

    def wrong(name, subset):
        return right(name, [shifted(code) for code in subset])

    right = ttfonts.makeToUnicodeCMap
    pdfmetrics.registerFont(ttfonts.TTFont("Vera", "Vera.ttf"))  # comes with reportlab
    with patch.object(ttfonts, "makeToUnicodeCMap", wrong):
        return _made(lambda page: _lines(page, LEFT, 56, 760, font="Vera"))


# ---- scans


def _reader(image: Image.Image) -> ImageReader:
    out = io.BytesIO()
    image.save(out, format="PNG")
    out.seek(0)
    return ImageReader(out)


def scan_image(texts: Sequence[str], *, dpi: int = 200, size=A4, font_size: float = 12) -> Image.Image:
    """A page of `texts` as a scanner gives it: drawn once as a PDF, then as pixels."""
    import pypdfium2

    page = _made(lambda c: _lines(c, texts, 72, size[1] - 90, step=font_size * 1.6, size=font_size), size)
    document = pypdfium2.PdfDocument(page)
    try:
        return document[0].render(scale=dpi / 72).to_pil().convert("RGB")
    finally:
        document.close()


def _of_images(images: Sequence[tuple[Image.Image, tuple[float, float]]], stamp: str | None = None) -> bytes:
    """One page for each image, the image over all of it. `stamp` is drawn as text on every page."""
    out = io.BytesIO()
    page = canvas.Canvas(out, invariant=1)
    for image, (width, height) in images:
        page.setPageSize((width, height))
        page.drawImage(_reader(image), 0, 0, width, height)
        if stamp:
            page.setFont("Helvetica", 9)
            page.drawString(width - 190, 20, stamp)
        page.showPage()
    page.save()
    return out.getvalue()


def stamped_scan() -> bytes:
    """A scanned page on which the archive's program has put one line of real text."""
    return _of_images([(scan_image(LEFT), A4)], stamp="Received 12 March 2026, archive copy 0417")


def sideways_scan() -> bytes:
    """A scanned page that lay sideways in the scanner."""
    image = scan_image(LEFT).transpose(Image.Transpose.ROTATE_90)
    return _of_images([(image, (A4[1], A4[0]))])


def upside_down_scan() -> bytes:
    return _of_images([(scan_image(LEFT).transpose(Image.Transpose.ROTATE_180), A4)])


def skewed_scan(degrees: float = 3) -> bytes:
    """A scanned page that went in at an angle."""
    turned = scan_image(LEFT).rotate(degrees, resample=Image.Resampling.BICUBIC, fillcolor="white")
    return _of_images([(turned, A4)])


# ---- large pages


A0 = (2384, 3370)


def a0_page() -> bytes:
    """A poster of 841 by 1,189 mm with nine lines of real text."""
    return _made(lambda page: _lines(page, (*LEFT, *FULL), 200, 3100, step=90, size=48), A0)


def a3_scan(dpi: int = 100) -> bytes:
    """An A3 page scanned at `dpi`."""
    return _of_images([(scan_image(LEFT, dpi=dpi, size=A3, font_size=20), A3)])


def huge_page(kind: str = "text", side: float = 14_400) -> bytes:
    """A page of 200 by 200 inches, the most the format allows, too large to draw at 100 dots an inch:
    lines of real text, an image of them (`scan`), or nothing (`blank`)."""
    if kind == "text":
        return _made(lambda page: _lines(page, LEFT, 1000, 13_000, step=600, size=300), (side, side))
    if kind == "blank":
        return _made(lambda page: page.showPage(), (side, side))
    return _of_images([(scan_image(LEFT, dpi=100), (side, side))])


# ---- forms and tables


def filled_form() -> bytes:
    """A form with two fields that have been filled in and a box that has been ticked."""

    def draw(page):
        _lines(page, ("Name of the vessel", "Length in metres", "Insured"), 56, 760, step=40)
        form = page.acroForm
        form.textfield(name="vessel", value="Grey Heron", x=200, y=752, width=200, height=20)
        form.textfield(name="length", value="11.4", x=200, y=712, width=200, height=20)
        form.checkbox(name="insured", checked=True, x=200, y=672, size=16)

    return _made(draw)


def _object(value, writer, made: dict):
    """`value` as an object of a PDF. A text that starts with "/" is a name, bytes are a string as they are, and
    every dictionary is an object of its own, so that two can name each other."""
    from pypdf import generic

    if id(value) in made:
        return made[id(value)][0]
    if isinstance(value, generic.StreamObject):
        return writer._add_object(value)
    if isinstance(value, dict):
        result = generic.DictionaryObject()
        made[id(value)] = writer._add_object(result), value  # kept, so that no other gets its id
        for key, item in value.items():
            result[generic.NameObject(key)] = _object(item, writer, made)
        return made[id(value)][0]
    if isinstance(value, list):
        return generic.ArrayObject(_object(item, writer, made) for item in value)
    if isinstance(value, bytes):
        return generic.ByteStringObject(value)
    if isinstance(value, str):
        return (generic.NameObject if value.startswith("/") else generic.TextStringObject)(value)
    if isinstance(value, int | float):
        return generic.FloatObject(value)
    return value if value is not None else generic.NullObject()


def look(text: str, font: dict | None = None):
    """What a file draws for a field: `text`, in a font of its own."""
    from pypdf import generic

    font = font or {"/Type": "/Font", "/Subtype": "/Type1", "/BaseFont": "/Helvetica"}
    stream = generic.DecodedStreamObject()
    stream.set_data(f"/Tx BMC BT /F1 10 Tf 2 5 Td ({text}) Tj ET EMC".encode("latin-1"))
    names = generic.DictionaryObject({generic.NameObject(k): generic.NameObject(v) for k, v in font.items()})
    fonts = generic.DictionaryObject({generic.NameObject("/F1"): names})
    entries = {
        "/Type": generic.NameObject("/XObject"),
        "/Subtype": generic.NameObject("/Form"),
        "/BBox": generic.ArrayObject([generic.NumberObject(v) for v in (0, 0, 200, 20)]),
        "/Resources": generic.DictionaryObject({generic.NameObject("/Font"): fonts}),
    }
    stream.update({generic.NameObject(key): value for key, value in entries.items()})
    return stream


def with_fields(
    pdf: bytes,
    fields: Sequence[dict],
    *,
    tree: Sequence[dict] = (),
    xfa: bool = False,
    drawn_again: bool = False,
) -> bytes:
    """`pdf` with `fields` on its first page, each a widget's dictionary as it stands in the file. `tree` holds the
    fields of the form that stand on no page. `drawn_again` asks the viewer to draw the fields itself."""
    from pypdf import PdfReader, PdfWriter, generic

    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf)))
    made: dict = {}
    widgets = [_object({"/Type": "/Annot", "/Subtype": "/Widget", **field}, writer, made) for field in fields]
    page = writer.pages[0]
    page[generic.NameObject("/Annots")] = generic.ArrayObject([*page.get("/Annots", []), *widgets])
    form = {"/Fields": [], "/XFA": "<xdp/>"} if xfa else {"/Fields": []}
    writer.root_object[generic.NameObject("/AcroForm")] = _object(form, writer, made)
    if drawn_again:
        writer.root_object["/AcroForm"][generic.NameObject("/NeedAppearances")] = generic.BooleanObject(True)
    named = writer.root_object["/AcroForm"]["/Fields"]
    named.extend([*widgets, *(_object(field, writer, made) for field in tree)])
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def text_field(value, x: float = 200, y: float = 752, width: float = 200, height: float = 20, **more) -> dict:
    """The dictionary of a text field that holds `value`; `more` are other entries, without their slash."""
    entries = {
        "/FT": "/Tx",
        "/T": f"at {x} {y}",
        "/F": 4,
        "/V": value,
        "/Rect": [x, y, x + width, y + height],
    }
    return entries | {f"/{key}": item for key, item in more.items()}


def labels(*texts: str, step: float = 40, size=A4, **more) -> bytes:
    """A page of `texts` below one another, as a form has its labels."""
    return _made(lambda page: _lines(page, texts, 56, size[1] - 82, step=step, **more), size)


def words_at(
    *words: tuple[float, float, str],
    font: str = "Helvetica",
    outlines: Sequence[tuple] = (),
    rules: Sequence[tuple] = (),
    brace: tuple[float, float] | None = None,
) -> bytes:
    """A page of texts, each at its place (x, y), of printed squares, as a form has them for its boxes, of ruled
    lines from (x0, y0) to (x1, y1), and of a brace that is as high as two lines."""

    def draw(page):
        page.setFont(font, 10)
        for rule in rules:
            page.line(*rule)
        for x, y, text in words:
            page.drawString(x, y, text)
        for x, y, size in outlines:
            page.rect(x, y, size, size)
        if brace:
            page.setFont(font, 24)
            page.drawString(*brace, "}")

    return _made(draw)


def scanned_form(marked: bool = False) -> bytes:
    """A form that was printed and scanned, and then filled in with a program: the labels are a picture, the
    values are typed. With `marked`, its box was ticked by hand before the scan, and not in the program."""
    image = scan_image(("Name of the vessel", "Length in metres", "Insured"), font_size=20)
    if marked:
        left, top, right, bottom = (v * 200 / 72 for v in (303, A4[1] - 693, 313, A4[1] - 683))
        ImageDraw.Draw(image).line([left, top, right, bottom], fill="black", width=4)

    def draw(page):
        page.drawImage(_reader(image), 0, 0, *A4)
        form = page.acroForm
        form.textfield(name="vessel", value="Grey Heron", x=300, y=744, width=200, height=20)
        form.textfield(name="length", value="11.4", x=300, y=712, width=200, height=20)
        form.checkbox(name="insured", checked=not marked, x=300, y=680, size=16)

    return _made(draw)


def cropped(
    pdf: bytes, crop: Sequence[float], rotation: int = 0, *, sheet=None, inherited: bool = False
) -> bytes:
    """`pdf` with a first page that shows only `crop`, turned by `rotation`. `sheet` is another MediaBox. The boxes
    can stand in the file at what the page belongs to."""
    from pypdf import PdfReader, PdfWriter, generic

    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf)))
    page = writer.pages[0]
    page[generic.NameObject("/Rotate")] = generic.NumberObject(rotation)
    boxes = {"/CropBox": crop, "/MediaBox": sheet or list(page["/MediaBox"])}
    for name, box in boxes.items():
        page.pop(name, None)
        holder = page["/Parent"].get_object() if inherited else page
        holder[generic.NameObject(name)] = generic.ArrayObject([generic.FloatObject(v) for v in box])
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def typed_page(rotation: int = 0, margins: tuple[float, float, float, float] = (0, 0, 0, 0)) -> bytes:
    """A page with nothing on it but one value, typed into a field. The page can be turned, and cropped by
    `margins`: at the left, below, at the right and above, before it is turned."""
    width, height = A4 if rotation % 180 == 0 else A4[::-1]  # reportlab turns the paper of such a page

    def draw(page):
        page.setPageRotation(rotation)
        page.setCropBox((margins[0], margins[1], width - margins[2], height - margins[3]))
        page.acroForm.textfield(
            name="vessel", value="Grey Heron", x=180, y=400, width=120, height=24, borderWidth=0
        )
        page.showPage()  # reportlab leaves out a page on which nothing was drawn

    return _made(draw)


def table_form(rows: Sequence[Sequence[str]], fields: Sequence[dict], spans: Sequence[tuple] = ()) -> bytes:
    """A ruled table with its top left corner at 56, 760, in columns of 110 points and rows of 20, with fields
    over it. `spans` are the cells that are one: their first and last (column, row)."""

    def draw(page):
        table = Table(rows, colWidths=[110] * len(rows[0]), rowHeights=20)
        merged = [("SPAN", *span) for span in spans]
        grid = [("GRID", (0, 0), (-1, -1), 0.5, colors.black), ("FONTSIZE", (0, 0), (-1, -1), 9), *merged]
        table.setStyle(TableStyle(grid))
        _, height = table.wrapOn(page, 500, 700)
        table.drawOn(page, 56, 760 - height)

    return with_fields(_made(draw), fields)


def _ruled(page, rows: list[list[str]], x: float, y: float, widths: float = 110) -> None:
    table = Table(rows, colWidths=[widths] * len(rows[0]), rowHeights=20)
    table.setStyle(
        TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.black), ("FONTSIZE", (0, 0), (-1, -1), 9)])
    )
    _, height = table.wrapOn(page, 500, 700)
    table.drawOn(page, x, y - height)


FEES = [
    ["Vessel", "Length", "Fee"],
    ["Grey Heron", "11.4 m", "1,250"],
    ["Blue Tern", "8.2 m", "940"],
    ["Red Kite", "14.0 m", "1,610"],
    ["White Gull", "6.5 m", "720"],
]


BASINS = [
    ("North", "1,250", "6 m"),
    ("South", "940", "4 m"),
    ("East", "1,610", "5 m"),
    ("West", "720", "3 m"),
]


def borderless_table() -> bytes:
    """Five rows of three columns, held together by nothing but their places."""

    def draw(page):
        page.setFont("Helvetica", 10)
        for number, row in enumerate(FEES):
            for column, text in enumerate(row):
                page.drawString(56 + 150 * column, 760 - 16 * number, text)

    return _made(draw)


def marked_amounts() -> bytes:
    """A ruled table and one without lines, each with a raised footnote mark on an amount and on a heading."""

    def raised(page, x: float, y: float, text: str, size: float, mark: str) -> None:
        page.setFont("Helvetica", size)
        page.drawString(x, y, text)
        page.setFont("Helvetica", 0.6 * size)
        page.drawString(x + page.stringWidth(text, "Helvetica", size), y + 0.4 * size, mark)

    def draw(page):
        _ruled(page, [["Basin", "Fee", "Depth"], ["North", "", "6 m"], ["South", "18", "4 m"]], 56, 760)
        raised(page, 172, 727, "1,250", 9, "3")
        for n, (basin, fee, depth) in enumerate((("Basin", "Fee", "Depth"), *BASINS)):
            page.setFont("Helvetica", 10)
            page.drawString(56, 600 - 14 * n, basin)
            page.drawString(350, 600 - 14 * n, depth)
            raised(page, 200, 600 - 14 * n, fee, 10, "2" if n in (0, 2) else "")

    return _made(draw)


def table_over_two_pages(repeat_header: bool = True) -> bytes:
    """A ruled table whose last rows stand on a second page, under its header again or not."""
    rows = [[f"Vessel {n}", f"{n + 5}.0 m", f"{n * 110:,}"] for n in range(1, 41)]

    def draw(page):
        _ruled(page, [FEES[0], *rows[:32]], 56, 780)
        page.showPage()
        _ruled(page, [FEES[0], *rows[32:]] if repeat_header else rows[32:], 56, 780)

    return _made(draw)
