# ruff: noqa
# No linter reads this file, because its messages would print lines of the closed pages.
"""Draw the generated pages of this closed set, and write their labels.

Run with:  cd THIS_FOLDER && PYTHONPATH=references/layout python make_pages.py [FOLDER]

Fifteen pages, each a document of its own, in thirteen PDFs. The labels come from the drawing (`drawing.py`
of the open half). There is no clock and no chance in it, so every run gives the same bytes. The typefaces
that ReportLab does not bring along lie in `fonts/`: Carlito and Caladea, which are free to pass on.

What `look.py` showed was looked at for every page. `check.py` tests that each visible character stands in
exactly one labelled box, and that each box holds the text of its label.

Two things to know when a score on these pages is read:

- Headings that stand in the margin were left out, because the README's rules allow two orders for them. So
  this half says nothing about them.
- After twelve of the fifteen pages had been chosen, a task list shown by the harness named an open work item
  of the reader: "read columns of short entries, blocks side by side and marginal headings in order". The pages
  were not adapted to it. Whether the headings in the margin were left out before or after that is not on record.
"""

import sys
from contextlib import contextmanager
from pathlib import Path

import drawing
import labels
from drawing import Column, Face, Flow, Sheet, drawn, width_of, words_of, wrap
from reportlab.lib.pagesizes import A4, LEGAL, LETTER, landscape
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

HERE = Path(__file__).resolve().parent


def _family(name: str, regular: str, bold: str, italic: str) -> None:
    drawing.FONTS[name] = {"": regular, "*": bold, "_": italic, "^": regular}


for _file in ("Caladea-Regular", "Caladea-Bold", "Caladea-Italic", "Carlito-Regular", "Carlito-Bold"):
    pdfmetrics.registerFont(TTFont(_file, str(HERE / "fonts" / f"{_file}.ttf")))
for _file in ("Vera", "VeraBd", "VeraIt"):  # these come with ReportLab
    pdfmetrics.registerFont(TTFont(_file, f"{_file}.ttf"))
_family("Caladea", "Caladea-Regular", "Caladea-Bold", "Caladea-Italic")
_family("Carlito", "Carlito-Regular", "Carlito-Bold", "Carlito-Regular")
_family("Vera", "Vera", "VeraBd", "VeraIt")
_family("Courier", "Courier", "Courier-Bold", "Courier-Oblique")


# --- tools --------------------------------------------------------------------------------------------------


@contextmanager
def ink(sheet: Sheet, *colour: float):
    """Draw text in a colour: one number is a grey, three are red, green and blue."""
    (sheet.canvas.setFillGray if len(colour) == 1 else sheet.canvas.setFillColorRGB)(*colour)
    yield
    sheet.canvas.setFillGray(0)


def box(sheet: Sheet, x0, top, x1, bottom, fill=None, line=None, thick=0.5, bend=0) -> None:
    canvas = sheet.canvas
    canvas.saveState()
    if fill is not None:
        canvas.setFillColorRGB(*fill)
    if line is not None:
        canvas.setStrokeColorRGB(*line)
        canvas.setLineWidth(thick)
    how = {"fill": int(fill is not None), "stroke": int(line is not None)}
    place = (x0, sheet.height - bottom, x1 - x0, bottom - top)
    if bend:
        canvas.roundRect(*place, bend, **how)
    else:
        canvas.rect(*place, **how)
    canvas.restoreState()


def shape(sheet: Sheet, points, fill=None, line=None, thick=0.8, closed=True) -> None:
    """A shape without text, through points that are given from the top left of the page."""
    canvas = sheet.canvas
    canvas.saveState()
    if fill is not None:
        canvas.setFillColorRGB(*fill)
    if line is not None:
        canvas.setStrokeColorRGB(*line)
        canvas.setLineWidth(thick)
    path = canvas.beginPath()
    path.moveTo(points[0][0], sheet.height - points[0][1])
    for x, y in points[1:]:
        path.lineTo(x, sheet.height - y)
    if closed:
        path.close()
    canvas.drawPath(path, fill=int(fill is not None), stroke=int(line is not None))
    canvas.restoreState()


def upright(sheet: Sheet, x: float, top: float, bottom: float, thick: float = 0.4) -> None:
    sheet.canvas.setLineWidth(thick)
    sheet.canvas.line(x, sheet.height - top, x, sheet.height - bottom)


def tick(sheet: Sheet, x: float, y: float, side: float = 8) -> None:
    """An empty box to put a cross in, standing on the line of text at y."""
    box(sheet, x, y - side + 0.5, x + side, y + 0.5, line=(0, 0, 0), thick=0.6)


def table(
    sheet: Sheet,
    face: Face,
    x0,
    widths,
    top,
    rows,
    ends=(),
    middle=(),
    pad=4,
    room=3,
    least=0,
    grid=False,
    under=(),
    shade=None,
) -> float:
    """A table whose cells may wrap, with one label for each height at which something is printed. `ends` are
    the columns that are set to the right, `middle` the centred ones, and `under` the rows with a rule beneath
    them. Gives the height at which the table ends."""
    edges = [x0 + sum(widths[:n]) for n in range(len(widths) + 1)]
    y = top
    for at, row in enumerate(rows):
        cells = [
            wrap(words_of(text), face, wide - 2 * pad, wide - 2 * pad)
            for text, wide in zip(row, widths, strict=True)
        ]
        heights = max(map(len, cells))
        tall = max(least, heights * face.leading + 2 * room)
        if shade and at in shade:
            box(sheet, x0, y, edges[-1], y + tall, fill=shade[at])
        for n in range(heights):
            pieces = []
            for column, lines in enumerate(cells):
                if n < len(lines):
                    left, right = edges[column] + pad, edges[column + 1] - pad
                    spare = right - left - width_of(lines[n], face)
                    x = left + (spare if column in ends else spare / 2 if column in middle else 0)
                    pieces.append((x, lines[n]))
            sheet.put(y + room + (n + 1) * face.leading - 0.25 * face.size, face, *pieces, role="table")
        if grid:
            sheet.rule(x0, edges[-1], y)
        y += tall
        if grid or at in under:
            sheet.rule(x0, edges[-1], y)
    if grid:
        for x in edges:
            upright(sheet, x, top, y, 0.5)
    return y


# --- 1. an examination paper: A4, Helvetica, one column with the marks at the right margin --------------------


def _asked(flow: Flow, number: str, text: str, marks: str = "", margin=0, hang=22, above=6) -> None:
    """A question with its number before it, and its marks at the right margin of its last line."""
    sheet, face = flow.sheet, flow.face
    flow.skip(above)
    column = flow.columns[flow.at]
    wide = column.x1 - column.x0 - margin - hang - 30
    lines = wrap(words_of(text), face, wide, wide)
    for n, words in enumerate(lines):
        x0, x1, top = flow.place(face.leading)
        pieces = [(x0 + margin, number)] if not n else []
        pieces.append((x0 + margin + hang, words))
        if marks and n == len(lines) - 1:
            pieces.append((x1 - width_of(words_of(marks), face), marks))
        sheet.put(top + face.leading - 0.25 * face.size, face, *pieces)


def _to_write_on(flow: Flow, number: int, margin: float, gap: float = 21) -> None:
    for _ in range(number):
        x0, x1, top = flow.place(gap)
        flow.sheet.rule(x0 + margin, x1 - 30, top + gap - 2, 0.4)


def exam(sheet: Sheet) -> None:
    """Questions with hanging numbers, their marks far off at the right margin, lines to write on, a small table
    and a figure. A bold sentence, a bold caption and a bold total are no headings."""
    face = Face("Helvetica", 10.5, 13)
    small = Face("Helvetica", 8, 10)
    x0, x1 = 58, 537
    sheet.centre(40, Face("Helvetica", 10, 12), 297.5, "*4*", role="furniture")
    flow = Flow(sheet, face, Column(x0, x1, 52, 803))
    flow.heading("*Section B: Weather and rivers*", face=Face("Helvetica", 13, 17), centre=True)
    flow.text("*Answer all the questions in this section.*", centre=True, above=3)
    flow.text(
        "Write your answers on the lines. You should spend about 30 minutes on this section.",
        centre=True,
        above=2,
    )
    _asked(
        flow,
        "*4*",
        "A class measured the rain that fell in the school yard in each of five weeks. Table 2 shows what "
        "they found.",
        above=10,
    )
    flow.text("*Table 2.* Rain in the school yard, March and April", centre=True, above=8, heading=None)
    flow.skip(4)
    _, _, top = flow.place(3 * 17.5)
    table(
        sheet,
        face,
        112,
        (120, 50, 50, 50, 50, 50),
        top,
        (
            ("Week", "1", "2", "3", "4", "5"),
            ("Rain (mm)", "12", "31", "8", "0", "24"),
            ("Days with rain", "3", "5", "2", "0", "4"),
        ),
        middle=(1, 2, 3, 4, 5),
        room=2,
        grid=True,
    )
    _asked(flow, "(a)", "In which week did the most rain fall?", "[1]", margin=22)
    _to_write_on(flow, 1, 44, 18)
    _asked(
        flow, "(b)", "Work out the mean rainfall of the five weeks. Show how you got your answer.", "[2]", 22
    )
    _to_write_on(flow, 1, 44, 18)
    _, _, top = flow.place(20)
    sheet.put(top + 16, face, (330, "Mean rainfall:"), (489, "mm"))
    sheet.rule(402, 485, top + 17, 0.4)
    _asked(
        flow,
        "(c)",
        "Dana says: “A week with more rainy days always has more rain.” Is she right for these five weeks? "
        "Give a reason from the table.",
        "[2]",
        22,
    )
    _to_write_on(flow, 2, 44, 18.5)
    _asked(
        flow,
        "*5*",
        "The plan of the rain gauge is drawn to a scale of 1 to 20. On the plan the funnel is 6 mm wide. How "
        "wide is the real funnel? Put a cross in one box.",
        "[1]",
        above=9,
    )
    flow.skip(4)
    _, _, top = flow.place(16)
    choices = ((80, "*A*  12 mm"), (190, "*B*  60 mm"), (300, "*C*  120 mm"), (410, "*D*  1.2 m"))
    sheet.put(top + 12, face, *((x + 14, text) for x, text in choices))
    for x, _ in choices:
        tick(sheet, x, top + 12, 8.5)
    _asked(flow, "*6*", "Figure 3 shows a valley between the hills and the sea.", above=9)
    flow.skip(5)
    _, _, top = flow.place(90)
    line = (0.2, 0.2, 0.2)
    box(sheet, 130, top, 465, top + 88, line=line)
    shape(
        sheet,
        [
            (130, top + 60),
            (165, top + 18),
            (188, top + 40),
            (222, top + 10),
            (262, top + 52),
            (330, top + 64),
            (420, top + 70),
            (465, top + 71),
            (465, top + 88),
            (130, top + 88),
        ],
        fill=(0.85, 0.85, 0.85),
        line=line,
    )
    shape(
        sheet,
        [
            (214, top + 24),
            (232, top + 40),
            (228, top + 55),
            (290, top + 68),
            (360, top + 74),
            (465, top + 73),
            (465, top + 80),
            (350, top + 82),
            (270, top + 74),
            (218, top + 58),
            (225, top + 42),
        ],
        fill=(0.55, 0.55, 0.55),
    )
    for x, foot in ((340, 65), (355, 66), (371, 67), (394, 68.5), (411, 69.5)):
        box(sheet, x, top + foot - 8, x + 9, top + foot, fill=(1, 1, 1), line=line)
        shape(
            sheet,
            [(x - 1, top + foot - 8), (x + 4.5, top + foot - 13), (x + 10, top + foot - 8)],
            fill=(0.3, 0.3, 0.3),
        )
    flow.text("*Figure 3*", centre=True, above=1)
    _asked(
        flow, "(a)", "Describe the shape of the valley near the hills, and its shape near the sea.", "[2]", 22
    )
    _to_write_on(flow, 2, 44, 18.5)
    _asked(
        flow,
        "(b)",
        "Explain why the river carries more water where it meets the sea than it does at its source.",
        "[3]",
        22,
    )
    _to_write_on(flow, 2, 44, 18.5)
    _asked(
        flow,
        "(c)",
        "The town wants to build forty houses on the flat land beside the river. Give one point for the plan "
        "and one against it.",
        "[2]",
        22,
    )
    for text, left in (("For:", 128), ("Against:", 146)):
        _, _, top = flow.place(20)
        sheet.put(top + 16, face, (102, text))
        sheet.rule(left, 507, top + 17, 0.4)
    _, _, top = flow.place(20)
    sheet.right(top + 17, face, x1, "*Total for Section B: 13 marks*")
    sheet.put(
        818,
        small,
        (x0, "Northern Schools Board 2026"),
        (262, "G02/1F/Jun26"),
        (490, "*Turn over*"),
        role="furniture",
    )


# --- 2. an application form: A4, Vera Sans, white titles on dark bars and fields in boxes ----------------------

DARK = (0.1, 0.22, 0.4)


def _bar(sheet: Sheet, top: float, number: str, title: str) -> float:
    box(sheet, 42, top, 553, top + 16, fill=DARK)
    with ink(sheet, 1):
        sheet.put(
            top + 11.5, Face("Vera", 9, 12), (48, f"*{number}*"), (64, f"*{title}*"), heading=True, level=2
        )
    return top + 16


def _fields(sheet: Sheet, top: float, height: float, *cells: tuple[float, str]) -> float:
    """A row of boxes to write in, each with its name in small letters at its upper edge."""
    x, pieces = 42, []
    for wide, name in cells:
        box(sheet, x, top, x + wide, top + height, line=(0.3, 0.3, 0.3))
        pieces.append((x + 4, name))
        x += wide
    sheet.put(top + 9, Face("Vera", 7.5, 9), *pieces)
    return top + height


def form(sheet: Sheet) -> None:
    """Rows of fields that stand side by side, one line each. The titles are white on dark bars."""
    face, small = Face("Vera", 8.5, 11.5), Face("Vera", 8, 10.5)
    sheet.put(50, Face("Vera", 13, 16), (42, "*Wexcombe Town Council*"), heading=None)
    for n, text in enumerate(("Parking Office", "Town Hall, 2 Market Square", "Telephone 0555 017 300")):
        sheet.right(43 + 10.5 * n, small, 553, text)
    sheet.rule(42, 553, 72, 1.2)
    sheet.put(
        93, Face("Vera", 14, 18), (42, "*Application for a resident’s parking permit*"), heading=True, level=1
    )
    flow = Flow(sheet, face, Column(42, 553, 101, 760))
    flow.text(
        "Use this form to ask for a new permit or to renew an old one. Write in black ink and in capital "
        "letters. A permit is given for one car at one address, and is good only for the streets of your own "
        "zone. The notes on page 2 say what we do with the facts that you give us."
    )
    y = _bar(sheet, flow.y + 8, "1", "About you")
    y = _fields(sheet, y, 27, (62, "Title"), (190, "First name"), (259, "Last name"))
    y = _fields(sheet, y, 27, (120, "Date of birth"), (165, "Telephone in the daytime"), (226, "E-mail"))
    y = _fields(sheet, y, 27, (401, "Address"), (110, "Postcode"))
    y = _fields(
        sheet, y, 27, (200, "Living there since"), (311, "Number of your last permit, if you had one")
    )
    y = _bar(sheet, y + 9, "2", "About the car")
    y = table(
        sheet,
        small,
        42,
        (111, 120, 150, 75, 55),
        y,
        (
            ("", "Registration number", "Make and model", "Colour", "Year"),
            ("First car", "", "", "", ""),
            ("Second car, if any", "", "", "", ""),
        ),
        least=19,
        room=4,
        grid=True,
    )
    owners = (
        (42, "Who is the registered owner?"),
        (217, "I am"),
        (277, "my employer"),
        (372, "a hire company"),
    )
    sheet.put(y + 15, face, *owners)
    for x, _ in owners[1:]:
        tick(sheet, x - 13, y + 15)
    y = _bar(sheet, y + 24, "3", "The permit you need")
    y += 3
    for text, price in (
        ("Twelve months, first car", "£48.00"),
        ("Twelve months, second car at the same address", "£96.00"),
        ("Six months, first car", "£27.00"),
        ("Book of ten day tickets for your visitors", "£15.00"),
    ):
        y += 13
        tick(sheet, 48, y)
        sheet.put(y, face, (64, text), (553 - width_of(words_of(price), face), price))
    y = _bar(sheet, y + 11, "4", "What to send with the form")
    flow = Flow(sheet, face, Column(42, 553, y + 4, 760))
    flow.text("Send copies, and not the papers themselves, because we cannot post them back.")
    for text in (
        "your driving licence, both sides;",
        "a bill, a tenancy agreement or a letter from your bank that is less than three months old and shows "
        "your name and your address;",
        "the registration document of the car and, when the car belongs to your employer, a letter which says "
        "that you may keep it at home.",
    ):
        flow.skip(3)
        tick(sheet, 48, flow.y + 11.5 - 0.25 * 8.5)
        flow.text(text, margin=22)
    y = _bar(sheet, flow.y + 9, "5", "Declaration")
    flow = Flow(sheet, face, Column(42, 553, y + 4, 760))
    flow.text(
        "I have read the notes on page 2. What I have written on this form is true and complete. I will send "
        "the permit back within ten days if I move house or sell the car. I know that a permit which is lent "
        "to someone else is taken away, and that the fee is not paid back."
    )
    y = _fields(sheet, flow.y + 6, 32, (341, "Signature"), (170, "Date"))
    y = _bar(sheet, y + 9, "6", "Where to take it")
    flow = Flow(sheet, face, Column(42, 553, y + 4, 790))
    flow.text(
        "Bring the form to the Parking Office on a working day between 8.30 and 16.30, or post it to the "
        "address at the top of this page. You can pay in cash or by card at the desk, and by cheque when you "
        "write. Please allow ten working days."
    )
    y = flow.y - 1
    box(sheet, 42, y + 10, 553, y + 53, fill=(0.88, 0.88, 0.88))
    sheet.put(y + 22, face, (48, "*For office use only*"), heading=None)
    fields = ((48, "Received"), (170, "Checked by"), (300, "Permit number"), (440, "Valid until"))
    sheet.put(y + 42, small, *fields)
    for left, right in ((91, 160), (222, 290), (367, 430), (490, 547)):
        sheet.rule(left, right, y + 43, 0.4)
    sheet.put(806, Face("Vera", 7.5, 9), (42, "RP1 (01/26)"), (507, "Page 1 of 2"), role="furniture")


# --- 3. a letter to parents, in German: A4, Carlito, one column with a slip to cut off ------------------------


def parents(sheet: Sheet) -> None:
    """A letter with a timetable and two lists. Two people sign it side by side, and below it is a slip to cut off."""
    face, small = Face("Carlito", 11, 14), Face("Carlito", 9, 11)
    x0, x1 = 66, 531
    sheet.put(62, Face("Carlito", 18, 22), (x0, "*Grundschule am Mühlbach*"), heading=None)
    sheet.put(
        77,
        small,
        (x0, "Lindenstraße 14, 73999 Auendorf · Telefon 07399 5521 · sekretariat@gs-muehlbach.example"),
    )
    sheet.rule(x0, x1, 83, 0.8)
    sheet.right(108, face, x1, "Auendorf, 4. Mai 2026")
    flow = Flow(sheet, face, Column(x0, x1, 122, 660))
    flow.text("An die Eltern der Klassen 3a und 3b")
    flow.text("*Wandertag der dritten Klassen am Dienstag, 19. Mai 2026*", above=11, heading=None)
    flow.text("Liebe Eltern,", above=9)
    flow.text(
        "am Dienstag, dem 19. Mai, wandern unsere dritten Klassen zur Burgruine Hohenfels. Der Weg führt am "
        "Mühlbach entlang und ist hin und zurück etwa acht Kilometer lang. Unterwegs bestimmen die Kinder "
        "Pflanzen für das Heft im Sachunterricht, und oben auf der Wiese wird gegrillt. Der Unterricht nach "
        "Stundenplan fällt an diesem Tag aus. Geplant ist:",
        above=5,
    )
    flow.skip(3)
    _, _, top = flow.place(6 * 14.5)
    table(
        sheet,
        face,
        x0 + 14,
        (66, 380),
        top,
        (
            ("8.00 Uhr", "Treffpunkt auf dem Schulhof, Einteilung der Gruppen"),
            ("8.20 Uhr", "Abmarsch durch das Mühltal"),
            ("10.30 Uhr", "Rast am Bach, Arbeitsblatt zu den Pflanzen"),
            ("12.00 Uhr", "Ankunft auf der Burgwiese, Grillen und freies Spiel"),
            ("13.45 Uhr", "Rückweg über den Höhenweg"),
            ("15.15 Uhr", "Ankunft an der Schule, Ende des Wandertags"),
        ),
        room=0.25,
    )
    flow.heading("*Was Ihr Kind braucht*", 2, above=9)
    for text in (
        "feste Schuhe und eine Regenjacke,",
        "einen Rucksack mit Frühstück und mindestens einem Liter zu trinken,",
        "etwas zum Grillen, gut verpackt und mit dem Namen versehen,",
        "eine Mütze und Sonnencreme.",
    ):
        flow.text(text, number="•", margin=14, indent=12, hang=12)
    flow.heading("*Kosten und Begleitung*", 2, above=9)
    flow.text(
        "Für Holz, Brot und Getränke auf der Wiese sammeln wir 4,50 Euro ein. Bitte geben Sie das Geld in "
        "einem Umschlag mit dem Namen des Kindes ab. Familien, die einen Zuschuss erhalten, wenden sich an das "
        "Sekretariat. Wir suchen außerdem für jede Klasse zwei Eltern, die uns begleiten."
    )
    flow.text(
        "*Bei schlechtem Wetter* verschieben wir den Wandertag auf Donnerstag, den 21. Mai. Sie erfahren es am "
        "Vorabend bis 18 Uhr über die Telefonkette.",
        above=5,
    )
    flow.text("Mit freundlichen Grüßen", above=9)
    _, _, top = flow.place(58)
    for x, name, role in (
        (x0, "Katrin Sailer", "Klassenlehrerin der 3a"),
        (x0 + 200, "Jonas Weidmann", "Klassenlehrer der 3b"),
    ):
        sheet.put(top + 41, face, (x, name))
        sheet.put(top + 54, face, (x, role))
    canvas = sheet.canvas
    y = flow.y + 14
    canvas.setDash(4, 3)
    sheet.rule(30, 160, y - 3)
    sheet.rule(435, 565, y - 3)
    canvas.setDash()
    sheet.centre(y, small, 297.5, "Bitte hier abtrennen und bis Dienstag, 12. Mai, zurückgeben")
    y += 27
    sheet.put(
        y,
        Face("Carlito", 12.5, 16),
        (x0, "*Rückmeldung zum Wandertag der dritten Klassen*"),
        heading=True,
        level=2,
    )
    y += 23
    sheet.put(y, face, (x0, "Name des Kindes:"), (410, "Klasse:"))
    sheet.rule(150, 400, y + 1.5, 0.4)
    sheet.rule(445, x1, y + 1.5, 0.4)
    for text, second, start in (
        ("Mein Kind nimmt am Wandertag teil.", "Mein Kind isst kein Fleisch.", None),
        ("Mein Kind hat diese Allergien:", None, 226),
        ("Ich kann die Klasse begleiten und bin zu erreichen unter:", None, 351),
    ):
        y += 19
        tick(sheet, x0, y, 8.5)
        pieces = [(x0 + 15, text)]
        if second:
            tick(sheet, 318, y, 8.5)
            pieces.append((333, second))
        sheet.put(y, face, *pieces)
        if start:
            sheet.rule(start, x1, y + 1.5, 0.4)
    y += 34
    sheet.rule(x0, 240, y - 10, 0.4)
    sheet.rule(300, x1, y - 10, 0.4)
    sheet.put(y, small, (x0, "Ort, Datum"), (300, "Unterschrift eines Elternteils"))


# --- 4. a book of 17 by 24 centimetres, Caladea: the contents in one column, and the index in two --------------

BOOK = (482, 680)


def book_contents(sheet: Sheet) -> None:
    """Chapters with a line in italics that says what is in them, and page numbers without dots."""
    face, small = Face("Caladea", 10.5, 14.5), Face("Caladea", 9, 11.5)
    x0, x1 = 58, 424
    sheet.put(78, Face("Caladea", 20, 24), (x0, "*Contents*"), heading=True, level=1)
    y = 108

    def entry(name: str, page: str, number: str = "") -> None:
        nonlocal y
        pieces = [(x0, number), (x0 + 22, name)] if number else [(x0, name)]
        sheet.put(y, face, *pieces, (x1 - width_of(words_of(page), face), page))
        y += face.leading

    def part(name: str) -> None:
        nonlocal y
        y += 9
        sheet.put(y, Face("Caladea", 9.5, 13), (x0, f"*{name}*"), heading=None)
        y += 17

    def about(text: str) -> None:
        nonlocal y
        y -= 2
        for words in wrap(words_of(text), small, 290, 290):
            sheet.put(y, small, (x0 + 22, words))
            y += small.leading
        y += 5

    for name, page in (
        ("List of pictures and maps", "vii"),
        ("Foreword", "ix"),
        ("Weights, measures and money", "xii"),
    ):
        entry(name, page)
    part("PART ONE: THE RIVER")
    entry("The first wheels", "3", "1")
    about("_Grinding by hand – the monks build a dam – a mill for every village_")
    entry("Whose water is it?", "24", "2")
    about("_The charter of 1254 – quarrels over a weir – a judge on horseback – how a river was sold_")
    entry("A year at Alder Mill", "49", "3")
    about("_Winter repairs – the spring flood – stones from France – the harvest rush_")
    part("PART TWO: FLOUR AND MONEY")
    entry("The miller’s share", "77", "4")
    about("_How the toll was taken – weights that lied – why nobody trusted a miller_")
    entry("Bread for the town", "103", "5")
    about("_The bakers of Arle – the price of a loaf – the riot in the market of 1795_")
    entry("Carters, barges and the new road", "131", "6")
    about("_Who carried the sacks – a boat stuck in the ice – the bridge that cost too much_")
    part("PART THREE: STEAM AND SILENCE")
    entry("The chimney at Barrow", "158", "7")
    about("_An engine comes by boat – two kinds of flour – the first strike_")
    entry("The last sack", "187", "8")
    about("_War bread – one mill after another – what the children remember_")
    entry("What is left to see", "212", "9")
    about("_Four walks – wheels that still turn – what lies under the grass_")
    y += 8
    for name, page in (
        ("Notes", "229"),
        ("Sources and further reading", "247"),
        ("Thanks", "255"),
        ("Index", "257"),
    ):
        entry(name, page)
    sheet.centre(646, small, 241, "v", role="furniture")


INDEX = """
A
abbots of Arle, 8–14, 26
- as judges, 31
- lose the mills, 45
accidents, 94, 168–170
- to children, 171
Alder Mill, 17, 49–72, _51_
- fire of 1811, 99
- sold for a crown, 205
- wheel rebuilt, 214
ale, malt for, 62, 118
apprentices, 82–86
- their food and beds, 84
- who ran away, 85
Arle (town), 10, 103–109
- market of, 112
- riot of 1795, 120–124, _122_
Arle, River, 3, _4_
- depth of, 29
- floods on, 19, 56, 191
- frozen, 66, 139
- made straight, 145
Ashby, Thomas (miller), 88–92; his daybook, 89, 96
B
bakers, 103–116
- fined, 110
- guild of, 104
barges, 131, 136–139, _137_
barley, 62–64, 118
Barrow Mill, 18, 158–180, _161_
- chimney of, 158, 163
- strike at, 174–178
beans, ground with the wheat in bad years, 87, 113
bells, to warn of an empty hopper, 59
Black Weir, 28, 33–37
- broken by ice, 67
bolting, _see_ sieves
bread
- brown and white, 113
- for the army, 189
- price of, 106–112, _108_
bridges, 22, 141–144
C
candles, forbidden in the mill, 98
carters, 132–135, 142
- wages of, 134
cats, 60, 97
charters
- of 1189, 11
- of 1254, 24–30, _25_
- a forged one, 35
Church Mill, 16, 44, 203
corn, _see_ barley; oats; rye; wheat
customs of the mill, 78–81
D
dams, 9, 28, 140
- of turf, 10
daybooks, 89, 134, 206
Dennis, Mary (last miller at Barrow), 195–198, _196_
- on wages, 197
dust
- explosions of, 169
- in the lungs, 170
E
eels, 20, 32, 79
- as rent, 21
engine, steam, 158–167, _162_
- coal for, 166
- sold as scrap, 204
F
fairs, 114
fines, 110, 126
fire, 98–101, 169
floods, _see_ Arle, River
flour
- mixed with chalk, 111
- sacks for, 133
- white, demand for, 164
frost, winter of 1814, 66–68, 139
G
geese, kept on the mill pond, 21, 80
gears, 53, _54_, 160
grindstones, _see_ millstones
guilds, 104, 107
"""


def book_index(sheet: Sheet) -> None:
    """Two columns of short lines: names, the numbers of pages, and under them what they are about."""
    face = Face("Caladea", 9, 10.8)
    sheet.put(78, Face("Caladea", 20, 24), (58, "*Index*"), heading=True, level=1)
    sheet.put(96, face, (58, "_Numbers in italics are the pages of pictures and maps._"))
    flow = Flow(sheet, face, Column(58, 232, 110, 625), Column(250, 424, 110, 625))
    for entry in INDEX.strip().splitlines():
        if len(entry) == 1:
            flow.heading(f"*{entry}*", face=Face("Caladea", 10.5, 13), heading=None, level=0, above=7)
        elif entry.startswith("- "):
            flow.text(entry[2:], margin=10, hang=10)
        else:
            flow.text(entry, hang=20)
    sheet.centre(646, Face("Caladea", 9, 11.5), 241, "257", role="furniture")


# --- 5. a quotation: Letter, Courier under a printed head, one column with a table between paragraphs ----------


def quotation(sheet: Sheet) -> None:
    """Typewriter text under a printed head. Two pairs of blocks stand side by side, and cells of the table wrap."""
    face, head = Face("Courier", 9.5, 11.8), Face("Times", 9.5, 11.5)
    x0, x1 = 58, 554
    sheet.put(58, Face("Times", 21, 24), (x0, "*Halden & Rowe*"), heading=None)
    sheet.put(72, Face("Times", 10.5, 12), (x0, "_Printers and bookbinders since 1952_"))
    for n, text in enumerate(
        ("17 Tanner Row, Millbrook 4410", "Telephone 0555 020 461", "orders@haldenrowe.example")
    ):
        sheet.right(49 + 11.5 * n, head, x1, text)
    sheet.rule(x0, x1, 80, 1)
    sheet.put(106, Face("Courier", 13, 15), (x0, "*QUOTATION*"), heading=True, level=1)
    for n, text in enumerate(
        ("Ms Grace Okafor", "Millbrook Summer Festival", "The Old Station", "Millbrook 4402")
    ):
        sheet.put(126 + 11.8 * n, face, (x0, text))
    for n, (name, value) in enumerate(
        (
            ("Number:", "Q-2618"),
            ("Date:", "14 April 2026"),
            ("Good until:", "15 May 2026"),
            ("Contact:", "Priya Nair"),
        )
    ):
        sheet.put(126 + 11.8 * n, face, (360, name), (440, value))
    flow = Flow(sheet, face, Column(x0, x1, 176, 745))
    flow.text("Dear Ms Okafor,")
    flow.text(
        "Thank you for asking us for a price. It is worked out from the files that you sent on 9 April and for "
        "the matt paper that you chose in our shop. All sums are in pounds.",
        above=5,
    )
    rows = (
        ("*No.*", "*Item*", "*Number*", "*Each*", "*Amount*"),
        (
            "1",
            "Programme of the festival, 48 pages, A5, stapled, four colours throughout on matt paper of 115 g",
            "2,500",
            "0.84",
            "2,100.00",
        ),
        ("2", "Cover of the same, board of 250 g, varnished on the outside", "2,500", "0.16", "400.00"),
        ("3", "Posters, A2, four colours, one side", "300", "1.15", "345.00"),
        ("4", "Tickets in books of 50, numbered 0001 to 4000, with a stub", "80", "3.60", "288.00"),
        ("5", "Delivery to two addresses in the town", "2", "24.50", "49.00"),
        ("", "Sum of the items", "", "", "3,182.00"),
        ("", "Less 5 % for a charity", "", "", "-159.10"),
        ("", "Tax, 20 %", "", "", "604.58"),
        ("", "*Total to pay*", "", "", "*3,627.48*"),
    )
    bottom = table(
        sheet,
        face,
        x0,
        (34, 262, 62, 58, 80),
        flow.y + 7,
        rows,
        ends=(2, 3, 4),
        room=1.8,
        pad=3,
        under=(0, 5, 8, 9),
    )
    sheet.rule(x0, x1, flow.y + 7)
    flow.y = bottom
    flow.heading("*What the price covers*", 2, above=10)
    flow.text(
        "One set of proofs on paper, one round of changes to the text, printing, folding, stapling and packing "
        "in boxes of 100. Colours are matched to the proof that you sign, and not to a screen."
    )
    flow.heading("*What may change it*", 2, above=8)
    for number, text in (
        ("1.", "More than 48 pages: 62.00 for every four pages."),
        ("2.", "Files that reach us after 1 May: a night shift costs 180.00."),
        (
            "3.",
            "A rise of more than 5 % in the price of paper before you order. We would ring you first, and you "
            "could take another paper.",
        ),
    ):
        flow.text(text, number=number, indent=23, hang=23)
    flow.heading("*How to order*", 2, above=8)
    flow.text(
        "Sign a copy of this page and send it back by post or by e-mail. Half of the total is due with the "
        "order. The other half is due thirty days after the last box has reached you."
    )
    flow.text("We would be glad to print your programme again this year.", above=5)
    flow.text("Yours sincerely,", above=5)
    flow.text("*Priya Nair*, customer service", above=22)
    _, _, top = flow.place(34)
    sheet.put(top + 28, face, (x0, "I accept this quotation:"), (405, "Date:"))
    sheet.rule(202, 392, top + 29.5, 0.4)
    sheet.rule(438, x1, top + 29.5, 0.4)
    sheet.centre(
        766,
        Face("Times", 8, 10),
        306,
        "Halden & Rowe Ltd, registered at Millbrook, no. 118 204. Bank: Millbrook Savings, account 40 118 772",
        role="furniture",
    )


# --- 6. a local newspaper, 235 by 315 millimetres: a page of news, and one of small advertisements ------------

NEWSPAPER = (666, 893)


def _soft(text: str) -> str:
    """A tilde stands where a word may be divided."""
    return text.replace("~", drawing.SOFT_HYPHEN)


def _before(sheet: Sheet, start: int, x: float, number: int) -> None:
    """Put the last `number` lines before the first line since `start` that begins at x or further right: a
    caption over two columns is read when these columns begin."""
    late = [sheet.lines.pop() for _ in range(number)][::-1]
    at = next(n for n in range(start, len(sheet.lines)) if sheet.lines[n]["box"][0] >= x - 1)
    sheet.lines[at:at] = late


def news(sheet: Sheet) -> None:
    """A story in four columns with a picture over the two in the middle, and under it a story in two columns, one
    in a single column and a grey box."""
    face, line = Face("Times", 9.5, 11), Face("Times", 9.5, 11)
    wide, gap = 139.5, 12
    at = [36 + n * (wide + gap) for n in range(4)]
    head = Face("Times", 9, 11)
    sheet.put(
        40,
        head,
        (36, "*6*"),
        (292, "_The Estuary Post_"),
        (630 - width_of(words_of("Thursday, 12 March 2026"), head), "Thursday, 12 March 2026"),
        role="furniture",
    )
    sheet.rule(36, 630, 46, 1.2)
    big = Face("Times", 34, 36)
    sheet.put(83, big, (36, "*Ferry may stop next winter as*"), heading=True, level=1)
    sheet.put(119, big, (36, "*slipway costs more than it earns*"), heading=True, level=1)
    sheet.put(
        141,
        Face("Times", 14, 17),
        (
            36,
            "_Council has until the end of May to find 310,000 pounds for the repair of the island landing_",
        ),
        heading=None,
    )
    top, foot = 154, 517
    photo = 176
    start = len(sheet.lines)
    flow = Flow(
        sheet,
        face,
        Column(at[0], at[0] + wide, top, foot),
        Column(at[1], at[1] + wide, top + photo + 28, foot),
        Column(at[2], at[2] + wide, top + photo + 28, foot),
        Column(at[3], at[3] + wide, top, foot),
        justify=True,
    )
    flow.text("*By Sarah Linnet*", face=Face("Helvetica", 8.5, 14))
    first = True
    for text in (
        "The ferry between Saltmarsh and the island of Hale may be tied up from Octo~ber to March, for the "
        "first time since the war. The coun~cil heard on Tuesday that the slip~way on the island side can no "
        "longer be patched, and that a new one will cost more than the boat earns in four years.",
        "Engin~eers who went down to look at it in Janu~ary found that the con~crete has come away from the "
        "iron in two places. They have told the coun~cil that lorries must stay off the slip~way from Monday, "
        "and that cars must follow in the autumn unless the work is done.",
        "“We are not talking about a coat of paint,” said Martin Odell, who looks after the har~bour works. "
        "“The whole foot of the slip~way has to be broken out and made again, and we can only work when the "
        "tide is low.”",
        "# *Four hours a day*",
        "The work would take about five months. Men can stand on the lower part for only four hours in each "
        "day, and in some weeks those hours fall at night. The cheap~est of three offers is 310,000 pounds. "
        "The coun~cil has set aside 90,000.",
        "About two hun~dred people live on Hale. Forty of them cross every day to work or to school, and the "
        "only shop on the island gets its goods by the first boat. In the winter months the ferry car~ries "
        "fewer than sixty people a day, and the fares do not pay for the fuel.",
        "Joan Petti~fer, who has kept the shop for thirty years, told the meet~ing that the island had been "
        "prom~ised a new slip~way twice before. “If the boat stops in Octo~ber I shall close in Octo~ber,” she "
        "said. “Nobody can keep bread and milk for six months.”",
        "# *A smaller boat*",
        "One idea is to hire a smaller boat that can land at the old stone pier. It would carry people and "
        "par~cels, but no cars, and it could not sail when the wind is in the north. The clerk put the cost "
        "at 1,100 pounds a week.",
        "The county has said that it will pay half of the slip~way if the coun~cil finds the other half by the "
        "end of May. A fund opened by the sail~ing club has reached 14,000 pounds, and the fish market has "
        "offered the use of its crane for nothing.",
        "Coun~cillors voted by eleven to two to ask the county for more time. They will meet again on 9 April "
        "in the school hall, and any~one may speak. A boat will wait to take people back to the island "
        "after~wards.",
        "# *Ninety letters*",
        "More than ninety letters have come in since the news became known. Most of them ask the coun~cil not "
        "to wait for the county. A doctor writes that she visits eleven people on the island who can~not leave "
        "their homes, and that she needs a boat every week of the year.",
        "The school expects that six fami~lies would have to find beds for their chil~dren in Saltmarsh during "
        "the winter. “We can find the beds,” said the head, Olive Brandon. “We can~not find parents.”",
        "The ferry has crossed the water since 1921. It stopped for two weeks in the great frost of 1963, and "
        "for one day in 1987, when the whole crew went to a wed~ding.",
    ):
        if text.startswith("# "):
            flow.heading(text[2:], 3, face=Face("Helvetica", 9.5, 12), above=6)
            first = True
        else:
            flow.text(_soft(text), indent=0 if first else 9)
            first = False
    left, right = at[1], at[2] + wide
    box(sheet, left, top + 4, right, top + photo, fill=(0.8, 0.83, 0.86))
    shape(
        sheet,
        [
            (left, top + 112),
            (left + 90, top + 104),
            (left + 190, top + 109),
            (right, top + 98),
            (right, top + photo),
            (left, top + photo),
        ],
        fill=(0.55, 0.6, 0.64),
    )
    shape(
        sheet,
        [(left + 60, top + 92), (left + 232, top + 92), (left + 214, top + 120), (left + 78, top + 120)],
        fill=(0.2, 0.22, 0.25),
    )
    box(sheet, left + 110, top + 66, left + 176, top + 92, fill=(0.93, 0.93, 0.93))
    box(sheet, left + 132, top + 48, left + 150, top + 66, fill=(0.35, 0.35, 0.35))
    shape(
        sheet,
        [(left, top + 150), (left + 120, top + 142), (left + 160, top + photo), (left, top + photo)],
        fill=(0.4, 0.4, 0.38),
    )
    caption = Face("Helvetica", 8, 10)
    sheet.put(
        top + photo + 11,
        caption,
        (left, "The ferry comes in at Hale on Monday. Lorries may not use the slipway"),
    )
    sheet.put(top + photo + 21, caption, (left, "any more. _Picture: Tom Reyes_"))
    _before(sheet, start, at[1], 2)

    sheet.rule(36, 630, 530, 1)
    title = Face("Times", 21, 23)
    sheet.put(556, title, (36, "*School’s hundred kinds of bean*"), heading=True, level=1)
    sheet.put(579, title, (36, "*win the county garden prize*"), heading=True, level=1)
    flow = Flow(
        sheet,
        line,
        Column(at[0], at[0] + wide, 588, 858),
        Column(at[1], at[1] + wide, 588, 858),
        justify=True,
    )
    flow.text("*By Daniel Osei*", face=Face("Helvetica", 8.5, 14))
    for n, text in enumerate(
        (
            "Pupils at Weir Lane School have won the county prize for the best school garden, with a plot that "
            "is no larger than a tennis court. The judges counted one hun~dred and four kinds of bean in it, "
            "some of them so rare that no shop sells the seed.",
            "It began with a biscuit tin. Four years ago a girl brought in a hand~ful of speckled beans which "
            "her grand~father had grown since he was a boy. The class planted them along the fence, and asked "
            "other families to look in their own sheds and drawers.",
            "“We thought we might get six or seven,” said Peter Amin, who teaches the older chil~dren. “By "
            "Christ~mas we had thirty tins on the window sill, and a letter from a lady in the north who sent us "
            "eleven more.”",
            "Each kind has a card with its name, the place it came from and the person who gave it. Every autumn "
            "the chil~dren dry the pods in the boiler room, and put aside enough seed for the next year. What "
            "is left goes into a soup for two hun~dred people.",
            "The prize is 500 pounds and a green~house, which will be put up in April. The school will use the "
            "money for a book with all of the cards in it. Copies will be sold at the summer fair.",
            "Anyone who has old seed at home, and can say where it came from, is asked to bring it to the "
            "school office before the end of the month.",
        )
    ):
        flow.text(_soft(text), indent=9 if n else 0)

    upright(sheet, at[2] - gap / 2, 539, 858)
    title = Face("Times", 16, 18)
    sheet.put(552, title, (at[2], "*Thieves take lead*"), heading=True, level=1)
    sheet.put(570, title, (at[2], "*from chapel roof*"), heading=True, level=1)
    flow = Flow(sheet, line, Column(at[2], at[2] + wide, 577, 858), justify=True)
    for n, text in enumerate(
        (
            "Rain came through the ceil~ing of the chapel in Marsh Road on Sunday, after thieves had taken "
            "most of the lead from its roof in the night. The organ was covered with coats and table cloths "
            "until the fire bri~gade came with a sheet.",
            "Police believe that at least three people took part, and that they had a van. A neigh~bour heard a "
            "noise at about two in the morn~ing, and thought that it was the wind.",
            "The chapel, which was built in 1838, stays closed until a cover has been fixed. The choir will meet "
            "at the fire station.",
            "“They left the ladder behind,” said the minis~ter, Ruth Calder. “It is a good one, and we mean to "
            "use it.”",
            "Anyone who saw a white van near the chapel on Satur~day night can ring the police on 0555 016 101.",
        )
    ):
        flow.text(_soft(text), indent=9 if n else 0)

    box(sheet, at[3], 539, 630, 858, fill=(0.9, 0.9, 0.9))
    flow = Flow(sheet, Face("Helvetica", 8.5, 10.6), Column(at[3] + 8, 624, 544, 856))
    flow.heading("*In brief*", 1, face=Face("Helvetica", 14, 18))
    for name, text in (
        (
            "Library open late",
            "The library in Quay Street stays open until eight on Wednesdays, from 18 March. The reading room "
            "keeps its old hours.",
        ),
        (
            "Bridge closed to lorries",
            "Lorries of more than seven tonnes cannot use Mill Bridge until the end of April. The way round is "
            "by the ring road.",
        ),
        (
            "Walk for the lifeboat",
            "A walk along the sea wall on 22 March raises money for the lifeboat. It starts at ten from the "
            "fish market.",
        ),
        (
            "Parrot found",
            "A grey parrot has been handed in at the fire station. It says “good morning” and a name, and its "
            "owner will be asked for both.",
        ),
        (
            "Market moves",
            "The market is held in the station yard on Saturday 21 March, because a race starts in the square.",
        ),
    ):
        flow.heading(f"*{name}*", 2, above=5)
        flow.text(text)


SMALL_ADS = """
# FOR SALE
*BED,* single, pine, with mattress, very clean, 45 pounds. Buyer collects. 0555 016 318.
*BICYCLE,* woman’s, three gears, basket, new tyres, 60 pounds. Ring 0555 016 402 after six.
*BOOKS,* about 200, sea and ships, sold as one lot, 80 pounds. 0555 016 377.
*CAMERA,* with two lenses and a bag, 75 pounds. 0555 016 427.
*CHAIRS,* six, oak, two with arms, need new seats, 90 pounds the set. 0555 016 351.
*COOKER,* gas, four rings, works well, 50 pounds. Can be brought to you in Saltmarsh. 0555 016 290.
*DINGHY,* ten feet, oars, trailer, leaks a little, 150 pounds. At the boatyard, ask for Len.
*DOLL’S HOUSE,* made by hand, four rooms, lights that work, 65 pounds. 0555 016 339.
*FIREWOOD,* ash, dry, cut and split, 70 pounds a load, brought to your door. 0555 016 455.
*GREENHOUSE,* six by eight feet, glass, to be taken down by the buyer, 40 pounds. 0555 016 384.
*HAY,* 60 small bales, kept dry, 4 pounds each. Brook Farm, Marsh Road.
*LADDER,* 24 feet, in two parts, as new, 55 pounds. 0555 016 409.
*PIANO,* upright, needs tuning. Free to anyone who can carry it down one flight of stairs. 0555 016 366.
*PRAM,* blue, used for one child, 35 pounds. 0555 016 412.
*SEWING MACHINE,* foot pedal, in its own table, 40 pounds. 0555 016 333.
*TOMATO PLANTS* from 1 May, 60 pence each. Order now. 8 Weir Lane, Saltmarsh.
*WARDROBE,* oak, three doors, large mirror, 70 pounds. 0555 016 356.
*WHEELS,* four, with winter tyres, for a small van, 90 pounds. 0555 016 304.
# WANTED
*GARAGE* to rent near Marsh Road, dry, for one small car. 0555 016 307.
*HENS,* three or four, laying, for a good home with a large run. 0555 016 398.
*OLD TOOLS,* planes, chisels, vices. Fair price paid, and I come to you. 0555 016 421.
*PHOTOGRAPHS* of the island before 1950, to copy and give back. Write to Box 14 at this paper.
*PIANO ACCORDION* for a learner, in any state. 0555 016 361.
*SPARE ROOM* for a student nurse, from May until August. 0555 016 393.
*WOOL,* any colour, for the hospital knitting group. Leave it at the library.
# ROOMS AND HOUSES
*CHAPEL HILL,* three bedrooms, small yard, gas heating, 620 pounds a month. Agent, 0555 016 800.
*HALE ISLAND,* cottage, two bedrooms, stove, garden, from April, 560 pounds a month. 0555 016 500.
*HOLIDAY HUT* on the north shore of Hale, sleeps four, 210 pounds a week in June. 0555 016 512.
*MILL BRIDGE,* flat over shop, one bedroom, own door, 430 pounds a month. Agent, 0555 016 800.
*QUAY STREET,* furnished room with use of kitchen, 85 pounds a week, bills paid. No smokers. 0555 016 344.
*QUIET COUPLE* seeks small house with garden in or near Saltmarsh, up to 650 pounds. Write to Box 17.
*SHOP* in Quay Street, 40 square metres, good window, from 1 May. Write to Box 21.
# WORK
*CLEANER* for chapel and hall, six hours a week. 0555 016 378.
*COOK* for primary school, 25 hours a week in term time. Write to the Head, Weir Lane School, by 27 March.
*DRIVER* with licence for lorries, five nights a week, fish market to the city. 0555 016 610.
*GARDENER,* one day a week, large old garden, own transport needed. 0555 016 349.
*JOINER* for new houses at Mill Bridge, to start at once. Ring the site, 0555 016 655.
*NURSE,* nights, small home for old people. Meals and uniform given. Matron, 0555 016 720.
*PAPER ROUND,* Marsh Road and Chapel Hill, for a boy or girl over 13. Ask at this office.
*SHOP ASSISTANT,* Saturdays only, baker in Market Square. Ask inside.
# SERVICES
*CARPETS CLEANED* in your home, 12 pounds a room. 0555 016 448.
*CLOCKS* of all kinds mended and cleaned. J. Skene, 14 Chapel Hill.
*GARDENS DUG,* hedges cut, rubbish taken away. 0555 016 432.
*HOUSE MOVES,* man with a van, by the hour or the day. 0555 016 419.
*TYPING* of letters and books, one pound a page. 0555 016 367.
# LESSONS
*DRIVING* with a patient teacher, car with two sets of pedals. 0555 016 690.
*GERMAN AND FRENCH* for school or travel, in your home or mine. 0555 016 388.
*VIOLIN,* beginners of any age, first lesson free. 0555 016 315.
# LOST AND FOUND
*FOUND,* silver ring with two initials, on the sea wall. Say which letters. 0555 016 371.
*LOST,* brown leather bag on the 5.40 bus, Friday 6 March. Keep the money, but please send back the letters. 0555 016 322.
*LOST,* tabby cat with white feet, answers to Admiral. Reward. 3 Chapel Hill. 0555 016 340.
# MEETINGS
*CHOIR,* Mondays at 7.30, in the fire station until further notice. New voices wanted, above all tenors.
*HISTORY SOCIETY,* 19 March at 8, library. A talk on the great frost, with pictures.
*SAILING CLUB,* yearly meeting on 26 March at 7 in the boathouse. Members only.
# FAMILY NOTICES
*MARLOW,* Edith, on 4 March, aged 91, at home on Hale. Funeral at the island church on Tuesday 17 March at two. No flowers, please.
*TREGEAR,* John, boatbuilder, on 7 March, after a short illness. There will be a meeting in his memory in May.
*SKENE.* The family of the late Harold Skene thank all who wrote, and the nurses of Ward 4.
# PUBLIC NOTICES
= SALTMARSH TOWN COUNCIL
+ Closing of Weir Lane
Weir Lane will be closed to all traffic between the school and the chapel from Monday 23 March to Friday 3 April 2026, so that a gas main can be renewed. People on foot may pass at all times. The way round for cars is by Marsh Road. The order and a plan can be seen at the Town Hall on working days from nine to four.
_A. Strand, Town Clerk_
+ Licence for a public house
I, Dora Finch, of 2 Quay Street, Saltmarsh, give notice that I have asked the county for a licence to sell beer and wine at the Old Net Loft, Quay Street, on every day from eleven in the morning to eleven at night. Anyone who objects must write to the Licensing Clerk, County Hall, by 9 April 2026.
"""


def small_ads(sheet: Sheet) -> None:
    """Five narrow columns, 10 points apart, with a run-in label in bold before each advertisement, and three boxes
    side by side below them."""
    head = Face("Times", 9, 11)
    sheet.put(
        40,
        head,
        (36, "Thursday, 12 March 2026"),
        (292, "_The Estuary Post_"),
        (620, "*13*"),
        role="furniture",
    )
    sheet.rule(36, 630, 46, 1.2)
    box(sheet, 36, 54, 630, 80, fill=(0, 0, 0))
    with ink(sheet, 1):
        sheet.centre(73, Face("Helvetica", 17, 20), 333, "*SMALL ADVERTISEMENTS*", heading=True, level=1)
    sheet.centre(
        93,
        Face("Helvetica", 8.5, 11),
        333,
        "To place an advertisement ring 0555 016 240 before noon on Tuesday. Twenty words cost 6 pounds, each "
        "further word 25 pence.",
    )
    sheet.rule(36, 630, 99)
    face, wide, gap = Face("Helvetica", 8.5, 10), 110.8, 10
    top, foot = 104, 652
    columns = [Column(36 + n * (wide + gap), 36 + n * (wide + gap) + wide, top, foot) for n in range(5)]
    for column in columns[1:]:
        upright(sheet, column.x0 - gap / 2, top, foot)
    flow = Flow(sheet, face, *columns)
    for text in SMALL_ADS.strip().splitlines():
        if text.startswith("# "):
            flow.heading(f"*{text[2:]}*", 2, face=Face("Helvetica", 9.5, 13), centre=True, above=7)
        elif text.startswith("= "):
            flow.text(f"*{text[2:]}*", centre=True, above=3, heading=None)
        elif text.startswith("+ "):
            flow.heading(f"*{text[2:]}*", 3, centre=True, above=5)
        else:
            start = len(sheet.lines)
            flow.text(text, above=0 if text.startswith("_") else 3)
            if sheet.lines[start]["text"] == text.split("*")[1 if text.startswith("*") else 0]:
                sheet.lines[start]["heading"] = None  # the label in bold fills its line
    line = (0, 0, 0)
    box(sheet, 36, 664, 267.6, 860, line=line, thick=1.2)
    x = (36 + 267.6) / 2
    text = Face("Times", 11, 14)
    sheet.centre(695, Face("Times", 18, 22), x, "*HARTLEY & DAUGHTER*", heading=None)
    sheet.centre(716, Face("Times", 13, 16), x, "Roofs, gutters and chimneys")
    sheet.centre(740, text, x, "Slates, tiles, lead and tin")
    sheet.centre(754, text, x, "Storm damage made safe on the same day")
    sheet.centre(775, text, x, "We come and look for nothing, and give you")
    sheet.centre(789, text, x, "the price in writing.")
    sheet.centre(820, Face("Times", 18, 21), x, "*0555 016 877*")
    sheet.centre(843, text, x, "Unit 4, Boatyard Road, Saltmarsh")
    box(sheet, 277.6, 664, 509.2, 860, fill=(0.88, 0.88, 0.88), line=line)
    x = (277.6 + 509.2) / 2
    text = Face("Helvetica", 9.5, 12)
    sheet.centre(692, Face("Helvetica", 17, 20), x, "*Spring sale at Moyle’s*", heading=None)
    sheet.centre(714, Face("Helvetica", 11, 14), x, "A quarter less until 28 March")
    for n, offer in enumerate(
        (
            "Single beds from 95 pounds",
            "Double beds from 140 pounds",
            "Kitchen tables from 70 pounds",
            "Carpet from 8 pounds a metre",
        )
    ):
        sheet.centre(738 + 13 * n, text, x, offer)
    sheet.centre(799, text, x, "We take your old bed away for 15 pounds.")
    sheet.centre(822, text, x, "Monday to Saturday, 9 to 5.30")
    sheet.centre(844, Face("Helvetica", 10, 13), x, "*Market Square, next to the bank*")
    box(sheet, 519.2, 664, 630, 860, line=line, thick=1.2)
    x = (519.2 + 630) / 2
    text = Face("Times", 11, 14)
    sheet.centre(695, Face("Times", 18, 21), x, "_Framed!_", heading=None)
    for n, offer in enumerate(("Pictures, maps and", "mirrors framed", "while you wait,", "from 12 pounds")):
        sheet.centre(719 + 14 * n, text, x, offer)
    sheet.centre(783, text, x, "Old frames mended")
    sheet.centre(822, text, x, "*6 Quay Street*")
    sheet.centre(838, text, x, "Closed on Mondays")


# --- 7. a leaflet of a hospital: A4 landscape, Carlito, three panels ------------------------------------------

BLUE = (0.05, 0.35, 0.5)


def leaflet(sheet: Sheet) -> None:
    """Three panels that are read one after the other. The one at the right is tinted, and has a small table."""
    face = Face("Carlito", 12, 15.2)
    big, side = Face("Carlito", 22, 26), Face("Carlito", 14.5, 19)
    box(sheet, 557.5, 0, 842, 595.3, fill=(0.87, 0.94, 0.96))
    panels = [Column(x, x + 243, 34, 560) for x in (27, 299.5, 572)]

    def heading(flow: Flow, text: str, above: float = 9) -> None:
        with ink(sheet, *BLUE):
            flow.heading(f"*{text}*", 2, face=side, above=above)

    def points(flow: Flow, *texts: str) -> None:
        for text in texts:
            flow.text(text, number="•", indent=11, hang=11, above=1)

    flow = Flow(sheet, face, panels[0])
    with ink(sheet, *BLUE):
        flow.heading("*Living with a plaster cast*", face=big)
    flow.text(
        "Your arm or leg has been put in plaster to keep the bone still while it heals. This leaflet tells you "
        "how to look after the cast, and when you should come back to us.",
        above=5,
    )
    heading(flow, "The first two days")
    flow.text("The plaster feels dry after half an hour, but it needs two days to become hard. Until then:")
    points(
        flow,
        "rest the cast on a pillow, and not on a hard table;",
        "leave it open to the air, and do not cover it with a coat or a blanket;",
        "do not stand on it, even if it feels firm;",
        "keep away from heaters and hair dryers, which can crack the plaster and burn the skin.",
    )
    heading(flow, "Swelling")
    flow.text(
        "Some swelling is normal. Keep the arm or leg higher than your heart as often as you can. Move your "
        "fingers or toes for a few minutes in every hour while you are awake."
    )
    flow.text("*Take off all rings at once,* because they are hard to remove later.", above=5)
    heading(flow, "Pain")
    flow.text(
        "You can take the tablets that you would take for a headache. Read the packet, and do not take more "
        "than it says. Pain that grows worse after the second day is not normal."
    )

    flow = Flow(sheet, face, panels[1])
    x0, x1, top = flow.place(112)
    box(sheet, x0, top + 2, x1, top + 104, fill=(0.87, 0.94, 0.96), bend=6)
    box(sheet, x0 + 34, top + 62, x1 - 34, top + 88, fill=(1, 1, 1), line=BLUE, thick=1, bend=12)
    box(sheet, x0 + 62, top + 38, x0 + 168, top + 64, fill=(0.75, 0.8, 0.83), line=BLUE, thick=1, bend=8)
    box(sheet, x0 + 166, top + 42, x0 + 202, top + 60, fill=(0.96, 0.85, 0.75), line=BLUE, thick=1, bend=7)
    heading(flow, "Washing", 4)
    flow.text(
        "The cast must stay dry. Tie a plastic bag over it before you wash, and keep it outside the bath. If "
        "the cast gets wet and goes soft, ring us on the same day."
    )
    heading(flow, "Itching")
    flow.text(
        "Do not push anything down inside the cast to scratch with. A pen or a knitting needle can break the "
        "skin, and a small cut under plaster may turn bad. Blowing cool air in at the top often helps."
    )
    heading(flow, "Work, school and driving")
    flow.text(
        "Most people go back to work or to school within a few days. You may not drive while you have a cast "
        "on, and your insurance will not pay if you do. Ask us for a letter if your employer needs one."
    )
    heading(flow, "When the cast comes off")
    flow.text(
        "The saw is loud, but it cannot cut the skin. Your arm or leg will look thin and feel stiff at first. "
        "Wash it with warm water, and use it a little more each day."
    )

    flow = Flow(sheet, face, panels[2])
    heading(flow, "Ring us at once if", 0)
    points(
        flow,
        "your fingers or toes turn blue or white, or feel cold;",
        "you cannot move them, or they tingle all the time;",
        "the cast feels much too tight;",
        "something smells bad, or you see a stain on the plaster;",
        "the cast is cracked, soft or loose.",
    )
    flow.text("*Plaster room: 0555 031 440*", face=Face("Carlito", 14, 18), above=8)
    heading(flow, "When we are here")
    _, _, top = flow.place(3 * 17)
    table(
        sheet,
        face,
        572,
        (125, 118),
        top,
        (
            ("Monday to Friday", "8.30 to 17.00"),
            ("Saturday", "9.00 to 12.00"),
            ("Sunday and holidays", "closed"),
        ),
        room=1.2,
        pad=0,
        under=(0, 1),
    )
    flow.text(
        "At all other times ring the emergency department on 0555 031 400. Someone there can always help you.",
        above=6,
    )
    heading(flow, "Your next visit")
    for name in ("Day and time:", "Room:", "Doctor:"):
        x0, x1, top = flow.place(20)
        sheet.put(top + 15, face, (x0, name))
        sheet.rule(x0 + 74, x1, top + 16.5, 0.4)
    flow.text(
        "Come ten minutes early, and wear a wide sleeve or wide trousers. If you cannot come, tell us the day "
        "before, so that someone else can have your place.",
        above=8,
    )
    flow.text("This leaflet can be had in large print and in six other languages. Ask at the desk.", above=6)
    sheet.put(
        578, Face("Carlito", 8, 10), (572, "St Anne’s Hospital, leaflet 114, May 2026"), role="furniture"
    )


# --- 8. a data sheet: Letter, Helvetica, two columns above and below a table -----------------------------------


def datasheet(sheet: Sheet) -> None:
    """Two columns, a ruled table across the page with its notes, and two tables side by side."""
    face, title = Face("Helvetica", 9, 11.4), Face("Helvetica", 11, 14)
    x0, x1 = 42, 570
    box(sheet, x0, 36, x1, 88, fill=(0.15, 0.15, 0.18))
    with ink(sheet, 1):
        sheet.put(61, Face("Helvetica", 22, 25), (54, "*TS-210*"), heading=True, level=1)
        sheet.put(
            78,
            Face("Helvetica", 11, 14),
            (54, "Temperature and humidity transmitter for cold stores"),
            heading=None,
        )
    left, right = (x0, 296), (316, x1)

    def points(flow: Flow, *texts: str) -> None:
        for text in texts:
            flow.text(text, number="–", indent=10, hang=10, above=1)

    flow = Flow(sheet, face, Column(*left, 98, 290))
    flow.heading("*Description*", 2, face=title)
    flow.text(
        "The TS-210 measures the temperature and the humidity of the air in cold stores, ripening rooms and "
        "greenhouses. It turns both values into standard current signals, which can be led over 300 metres of "
        "ordinary cable. The sensor sits behind a filter of sintered steel that keeps out water and dust.",
        above=2,
    )
    flow.text(
        "Each transmitter is checked at three points before it leaves the factory. The results are printed on "
        "a label inside the cover.",
        above=4,
    )
    flow.heading("*Applications*", 2, face=title, above=8)
    flow.skip(1)
    points(flow, "cold stores and freezing tunnels", "ripening rooms for fruit", "museums and archives")
    flow = Flow(sheet, face, Column(*right, 98, 290))
    flow.heading("*Features*", 2, face=title)
    flow.skip(1)
    points(
        flow,
        "from –40 to +60 °C and from 0 to 100 % relative humidity",
        "two outputs of 4 to 20 mA, each with its own supply",
        "housing to IP 65, with a cover that cannot be lost",
        "display that can be read from three metres (type D)",
        "new sensor fitted in one minute, without tools",
    )
    flow.heading("*Mounting*", 2, face=title, above=8)
    flow.text(
        "Fix the housing to a wall or a post with two screws, with the filter pointing down. Keep it at least "
        "half a metre away from doors, fans and lamps. Do not paint the filter, and do not touch the sensor "
        "with your fingers when you change it.",
        above=2,
    )
    sheet.put(
        295,
        face,
        (x0, "*Table 1. Measuring and electrical data* (at 23 °C and 24 V, unless stated otherwise)"),
        heading=None,
    )
    grey = (0.9, 0.9, 0.9)
    bottom = table(
        sheet,
        face,
        x0,
        (128, 154, 50, 56, 50, 90),
        301,
        (
            ("*Parameter*", "*Conditions*", "*Min.*", "*Typical*", "*Max.*", "*Unit*"),
            ("*Temperature*", "", "", "", "", ""),
            ("Range", "", "–40", "", "+60", "°C"),
            ("Accuracy", "0 to 40 °C", "", "±0.2", "±0.4", "°C"),
            ("", "rest of the range", "", "±0.4", "±0.8", "°C"),
            ("Response time^1^", "moving air, 1 m/s", "", "90", "140", "s"),
            ("*Humidity*", "", "", "", "", ""),
            ("Range", "no dew on the sensor", "0", "", "100", "% RH"),
            ("Accuracy", "10 to 90 % RH", "", "±1.5", "±2.5", "% RH"),
            ("Drift", "clean air", "", "0.5", "1", "% RH a year"),
            ("*Supply and outputs*", "", "", "", "", ""),
            ("Supply voltage", "direct current", "12", "24", "30", "V"),
            ("Current used", "both outputs at 20 mA", "", "42", "48", "mA"),
            ("Load on each output^2^", "supply of 24 V", "0", "", "500", "ohm"),
            ("Storage", "without condensation", "–50", "", "+70", "°C"),
        ),
        middle=(2, 3, 4),
        room=1.9,
        grid=True,
        shade={0: (0.8, 0.8, 0.8), 1: grey, 6: grey, 10: grey},
    )
    small = Face("Helvetica", 7.5, 9.5)
    sheet.put(
        bottom + 10,
        small,
        (x0, "^1^ Time to reach 63 % of a sudden change, with the steel filter."),
        role="note",
    )
    sheet.put(bottom + 19.5, small, (x0, "^2^ The load includes the resistance of the cable."), role="note")
    y = bottom + 30
    flow = Flow(sheet, face, Column(*left, y, 745))
    flow.heading("*Connections*", 2, face=title)
    bottom = table(
        sheet,
        face,
        x0,
        (50, 130, 74),
        flow.y + 3,
        (
            ("*Terminal*", "*Signal*", "*Wire*"),
            ("1", "supply, plus", "red"),
            ("2", "temperature, 4 to 20 mA", "white"),
            ("3", "humidity, 4 to 20 mA", "green"),
            ("4", "supply, minus", "black"),
        ),
        room=1.6,
        grid=True,
    )
    flow.y = bottom
    flow.text("Tighten the screws of the terminals by hand only, to no more than 0.4 Nm.", above=4)
    flow = Flow(sheet, face, Column(*right, y, 745))
    flow.heading("*Ordering*", 2, face=title)
    bottom = table(
        sheet,
        face,
        right[0],
        (76, 178),
        flow.y + 3,
        (
            ("*Code*", "*Type*"),
            ("TS-210-A", "without display, plastic housing"),
            ("TS-210-D", "with display, plastic housing"),
            ("TS-210-S", "without display, steel housing"),
            ("FS-21", "spare filter, pack of five"),
        ),
        room=1.6,
        grid=True,
    )
    flow.y = bottom
    flow.text("Delivered in two weeks. A test report for each unit can be ordered with it.", above=4)
    sheet.rule(x0, x1, 751)
    sheet.put(
        762,
        Face("Helvetica", 7.5, 9.5),
        (x0, "Norvane Instruments"),
        (232, "TS-210 data sheet, revision C, 02/2026"),
        (558, "1/4"),
        role="furniture",
    )


# --- 9. a school book: 200 by 250 millimetres, Times, notes in the outer margin and a box to work with ----------

GREEN = (0.1, 0.4, 0.2)
BOOK_OF_SCHOOL = (567, 709)


def textbook(sheet: Sheet) -> None:
    """Notes stand in the right margin beside the text, and a box with two blocks in it runs across below both."""
    face, note = Face("Times", 11, 13.8), Face("Helvetica", 8.5, 10.8)
    head = Face("Helvetica", 8.5, 10)
    sheet.put(38, head, (50, "Chapter 4: Plants and water"), (508, "*63*"), role="furniture")
    sheet.rule(50, 518, 44)
    flow = Flow(sheet, face, Column(50, 384, 54, 566))
    with ink(sheet, *GREEN):
        flow.heading("*4.2 How water climbs a tree*", face=Face("Helvetica", 16, 21))
    flow.text(
        "A tall beech lifts more than two hundred litres of water a day from the soil to its highest leaves. "
        "It has no heart and no pump, and it makes no noise. For a long time nobody could say how it is done. "
        "The answer lies in the leaves, and not in the roots.",
        above=3,
    )
    with ink(sheet, *GREEN):
        flow.heading("*The pull from above*", 2, face=Face("Helvetica", 11.5, 15), above=8)
    flow.text(
        "The underside of a leaf has thousands of tiny holes, which open in the light to let air in. While "
        "they are open, water escapes through them as vapour. Each drop that leaves pulls on the water behind "
        "it. The water in the wood hangs together like a long, thin thread, so the pull is felt all the way "
        "down to the root."
    )
    flow.text(
        "On a dry and windy day the pull is strong, and the trunk of the tree even grows a little thinner. At "
        "night the holes close, the pull stops, and the trunk swells again.",
        indent=14,
    )
    flow.skip(6)
    x0, x1, top = flow.place(98)
    box(sheet, x0, top, x1, top + 94, fill=(0.93, 0.96, 0.92))
    box(sheet, x0, top + 72, x1, top + 94, fill=(0.62, 0.5, 0.38))
    shape(
        sheet,
        [(x0 + 152, top + 74), (x0 + 158, top + 40), (x0 + 172, top + 40), (x0 + 178, top + 74)],
        fill=(0.45, 0.33, 0.2),
    )
    for dx, dy, size in ((118, 26, 30), (165, 18, 36), (208, 28, 28)):
        sheet.canvas.setFillColorRGB(0.35, 0.6, 0.35)
        sheet.canvas.ellipse(
            x0 + dx - size,
            sheet.height - top - dy - 15,
            x0 + dx + size,
            sheet.height - top - dy + 15,
            fill=1,
            stroke=0,
        )
    sheet.canvas.setFillGray(0)
    for dx in (140, 165, 190):
        shape(
            sheet, [(x0 + dx, top + 90), (x0 + 165, top + 72)], line=(0.2, 0.4, 0.75), thick=1.2, closed=False
        )
    shape(sheet, [(x0 + 165, top + 72), (x0 + 165, top + 22)], line=(0.2, 0.4, 0.75), thick=2, closed=False)
    flow.text(
        "*Figure 4.5* The thread of water runs from the soil to the leaves. It never comes to an end as long as "
        "the leaves are in the light.",
        face=note,
    )
    with ink(sheet, *GREEN):
        flow.heading("*How we know*", 2, face=Face("Helvetica", 11.5, 15), above=9)
    flow.text(
        "If the water were pushed up from below, a cut trunk would run like a tap. It does not. When a tree is "
        "felled in summer, the water in the stump shrinks back from the cut, because the thread has broken. A "
        "branch in a vase goes on drinking through its open end as long as it has leaves."
    )
    flow.text(
        "You can even hear the thread break. In a long dry summer, a microphone pressed against the bark picks "
        "up small clicks. Each click is a pipe that has filled with air.",
        indent=14,
    )
    side = Flow(sheet, note, Column(402, 518, 86, 520))
    with ink(sheet, *GREEN):
        side.text("*Key words*", face=Face("Helvetica", 10, 13), role="note", heading=None)
    for text in (
        "*vapour* water in the form of a gas",
        "*xylem* the narrow pipes in the wood that carry water upwards",
        "*root hair* a fine thread on a root that takes in water from the soil",
        "*transpiration* the loss of water from the leaves of a plant",
    ):
        side.text(text, role="note", above=5)
    side.y = 300
    with ink(sheet, *GREEN):
        side.text("*Did you know?*", face=Face("Helvetica", 10, 13), role="note", heading=None)
    side.text(
        "The tallest trees are more than a hundred metres high. The thread of water in them pulls as hard as "
        "a car that hangs on a rope as thick as your finger.",
        role="note",
        above=3,
    )
    side.y = 436
    with ink(sheet, *GREEN):
        side.text("*Remember*", face=Face("Helvetica", 10, 13), role="note", heading=None)
    side.text("The root lets the water in. The leaf pulls it up.", role="note", above=3)
    top = flow.y + 11
    box(sheet, 50, top, 518, top + 104, fill=(0.9, 0.95, 0.9), line=GREEN, bend=5)
    with ink(sheet, *GREEN):
        sheet.put(
            top + 18,
            Face("Helvetica", 12, 15),
            (62, "*Try it yourself: a stick of celery in two colours*"),
            heading=True,
            level=2,
        )
    inner = Face("Helvetica", 9, 12)
    flow = Flow(sheet, inner, Column(62, 188, top + 25, 682))
    flow.text("*You need*", heading=None)
    for text in (
        "a stick of celery with leaves",
        "two glasses of water",
        "red ink and blue ink",
        "a sharp knife",
    ):
        flow.text(text)
    flow = Flow(sheet, inner, Column(206, 508, top + 25, 682))
    flow.text("*What to do*", heading=None)
    for number, text in enumerate(
        (
            "Split the stick from the foot to the middle.",
            "Stand one half in the red water and the other in the blue.",
            "Leave the glasses on a window sill for two hours, and then look at the leaves.",
            "Cut across the stick. What do the coloured spots show?",
        ),
        start=1,
    ):
        flow.text(text, number=str(number), indent=13, hang=13)
    flow = Flow(sheet, face, Column(50, 518, top + 113, 695))
    with ink(sheet, *GREEN):
        flow.heading("*Questions*", 2, face=Face("Helvetica", 11.5, 15))
    for number, text in enumerate(
        (
            "Why does a cut trunk not run like a tap?",
            "On which days does a tree lift the most water? Give two reasons.",
            "A gardener takes half of the leaves off a small tree before he moves it. How does this help?",
        ),
        start=1,
    ):
        flow.text(text, number=f"{number}.", indent=16, hang=16)


# --- 10. a by-law in two languages: Legal, Times, English at the left and French at the right -------------------

# How a paragraph is set: its number, how far its text stands from the margin, and the space above it.
_KINDS = {
    "agency": {"centre": True, "heading": None, "above": 0},
    "title": {"centre": True, "heading": True, "level": 1, "above": 3},
    "date": {"centre": True, "above": 3},
    "head": {"heading": True, "level": 2, "above": 9},
    "text": {"above": 4},
    "word": {"margin": 18, "above": 3},
    "part": {"margin": 18, "indent": 16, "hang": 16, "above": 2},
}

BYLAW = (
    ("agency", "*COUNTY OF SAINT-AUBIN*", "*COMTÉ DE SAINT-AUBIN*"),
    ("title", "*By-law respecting noise*", "*Règlement concernant le bruit*"),
    ("date", "_Adopted on 12 February 2026_", "_Adopté le 12 février 2026_"),
    (
        "text",
        "The Council of the County of Saint-Aubin enacts as follows:",
        "Le conseil du comté de Saint-Aubin édicte ce qui suit :",
    ),
    ("head", "*Definitions*", "*Définitions*"),
    (
        "text",
        "*1* The following definitions apply in this by-law.",
        "*1* Les définitions qui suivent s’appliquent au présent règlement.",
    ),
    (
        "word",
        "*inspector* means a person named by the Council under section 9.",
        "*inspecteur* Personne désignée par le conseil en vertu de l’article 9.",
    ),
    (
        "word",
        "*machine* includes a saw, a drill, a pump and any engine that is not part of a vehicle.",
        "*machine* S’entend notamment d’une scie, d’une perceuse, d’une pompe et de tout moteur qui ne fait pas "
        "partie d’un véhicule.",
    ),
    (
        "word",
        "*noise* means any sound that can disturb a person of ordinary habits.",
        "*bruit* Tout son susceptible de troubler une personne d’habitudes ordinaires.",
    ),
    (
        "word",
        "*quiet zone* means the land within 150 metres of a hospital, a home for the aged or a school in "
        "session.",
        "*zone de silence* Les terrains situés à moins de 150 mètres d’un hôpital, d’une résidence pour "
        "personnes âgées ou d’une école pendant les heures de classe.",
    ),
    ("head", "*General rule*", "*Règle générale*"),
    (
        "text",
        "*2* No person shall make, or allow another person to make, a noise that disturbs the peace of those "
        "who live nearby.",
        "*2* Nul ne peut faire ni laisser faire un bruit qui trouble la tranquillité du voisinage.",
    ),
    ("head", "*Quiet hours*", "*Heures de silence*"),
    (
        "text",
        "*3* (1) No person shall use a machine out of doors",
        "*3* (1) Il est interdit d’utiliser une machine à l’extérieur :",
    ),
    (
        "part",
        "(a)|on a working day, before 7 a.m. or after 8 p.m.;",
        "a)|un jour ouvrable, avant 7 h ou après 20 h;",
    ),
    (
        "part",
        "(b)|on a Saturday, before 9 a.m. or after 6 p.m.; or",
        "b)|le samedi, avant 9 h ou après 18 h;",
    ),
    (
        "part",
        "(c)|on a Sunday or a holiday, at any time.",
        "c)|le dimanche et les jours fériés, à toute heure.",
    ),
    (
        "text",
        "(2) In a quiet zone, music that can be heard in the street is forbidden at all hours.",
        "(2) Dans une zone de silence, la musique audible de la rue est interdite à toute heure.",
    ),
    ("head", "*Exceptions*", "*Exceptions*"),
    ("text", "*4* This by-law does not apply to", "*4* Le présent règlement ne s’applique pas :"),
    (
        "part",
        "(a)|church bells, sirens and school bells;",
        "a)|aux cloches d’église, aux sirènes et aux sonneries d’école;",
    ),
    ("part", "(b)|the clearing of snow from roads and roofs;", "b)|au déneigement des routes et des toits;"),
    (
        "part",
        "(c)|work that must be done at once to protect life or property; and",
        "c)|aux travaux urgents nécessaires à la protection des personnes ou des biens;",
    ),
    (
        "part",
        "(d)|farm work between 5 a.m. and 10 p.m. from May to October.",
        "d)|aux travaux agricoles effectués entre 5 h et 22 h, de mai à octobre.",
    ),
    ("head", "*Permits*", "*Permis*"),
    (
        "text",
        "*5* (1) The Clerk may give a permit for a fair, a concert or a building site to which section 3 would "
        "otherwise apply.",
        "*5* (1) Le greffier peut délivrer un permis pour une foire, un concert ou un chantier auquel l’article "
        "3 s’appliquerait autrement.",
    ),
    (
        "text",
        "(2) The request is made in writing at least 15 days before the event, and states the place, the hours "
        "and the name of the person who answers for the noise.",
        "(2) La demande est présentée par écrit au moins 15 jours avant l’événement. Elle indique le lieu, les "
        "heures et le nom de la personne responsable du bruit.",
    ),
    ("head", "*Inspection*", "*Inspection*"),
    (
        "text",
        "*6* An inspector may measure a noise from any public place and, with the consent of the occupant, from "
        "a private one.",
        "*6* L’inspecteur peut mesurer le bruit depuis tout lieu public et, avec le consentement de l’occupant, "
        "depuis un lieu privé.",
    ),
    (
        "text",
        "*7* An inspector who finds that this by-law is not respected shall first give a warning in writing.",
        "*7* L’inspecteur qui constate une infraction au présent règlement donne d’abord un avertissement écrit.",
    ),
    ("head", "*Offence and fines*", "*Infraction et amendes*"),
    (
        "text",
        "*8* A person who does not respect this by-law after a warning is liable to a fine of $150 for a "
        "first offence and of $400 for each later one.",
        "*8* Quiconque contrevient au présent règlement après un avertissement est passible d’une amende de "
        "150 $ pour une première infraction et de 400 $ pour chaque récidive.",
    ),
    ("head", "*Inspectors*", "*Inspecteurs*"),
    (
        "text",
        "*9* The Council names the inspectors in January of each year. Their names are posted at the County "
        "Office.",
        "*9* Le conseil désigne les inspecteurs en janvier de chaque année. Leurs noms sont affichés au bureau "
        "du comté.",
    ),
    ("head", "*Repeal and coming into force*", "*Abrogation et entrée en vigueur*"),
    ("text", "*10* By-law 1998-03 is repealed.", "*10* Le règlement 1998-03 est abrogé."),
    (
        "text",
        "*11* This by-law comes into force on 1 April 2026.",
        "*11* Le présent règlement entre en vigueur le 1er avril 2026.",
    ),
)


def bylaw(sheet: Sheet) -> None:
    """Each paragraph stands level with its translation, and each language is read to its end."""
    face, title = Face("Times", 10, 11.8), Face("Times", 13, 16)
    head = Face("Times", 9, 11)
    sheet.put(
        44,
        head,
        (54, "By-law 2026-14"),
        (303.5, "3"),
        (558 - width_of(words_of("Règlement 2026-14"), head), "Règlement 2026-14"),
        role="furniture",
    )
    sheet.rule(54, 558, 50)
    columns = Column(54, 294, 60, 960), Column(318, 558, 60, 960)

    def height(kind: str, text: str) -> float:
        how, used = _KINDS[kind], title if kind == "title" else face
        wide = 240 - how.get("margin", 0) - how.get("hang", 0)
        return how["above"] + used.leading * len(wrap(words_of(text.split("|")[-1]), used, wide, wide))

    starts = [60.0]
    for kind, *texts in BYLAW:
        starts.append(starts[-1] + max(height(kind, text) for text in texts))
    for side, column in enumerate(columns):
        flow = Flow(sheet, face, column, justify=True)
        for (kind, *texts), start in zip(BYLAW, starts, strict=False):
            how = dict(_KINDS[kind])
            number, _, text = texts[side].rpartition("|")
            flow.y = start + how.pop("above")
            flow.text(text, number=number, **how, **({"face": title} if kind == "title" else {}))
    upright(sheet, 306, 60, starts[-1])


# --- 11. a quick start guide: Letter landscape, Vera Sans, six numbered panels and a table -----------------------


def _device(sheet: Sheet, x: float, y: float, step: int) -> None:
    """A small drawing without words for each step; x and y are its upper left corner."""
    dark, pale, white = (0.25, 0.27, 0.3), (0.82, 0.84, 0.87), (1, 1, 1)
    if step == 1:
        shape(
            sheet,
            [(x + 20, y + 22), (x + 90, y + 22), (x + 100, y + 54), (x + 10, y + 54)],
            fill=(0.8, 0.68, 0.5),
            line=dark,
        )
        box(sheet, x + 36, y + 6, x + 74, y + 30, fill=pale, line=dark, bend=3)
        return
    box(sheet, x + 14, y + 16, x + 96, y + 54, fill=pale, line=dark, bend=5)
    box(sheet, x + 30, y + 40, x + 80, y + 45, fill=dark)
    if step == 2:
        shape(
            sheet,
            [(x + 14, y + 18), (x + 34, y + 2), (x + 104, y + 2), (x + 96, y + 18)],
            fill=white,
            line=dark,
        )
        box(sheet, x + 42, y + 20, x + 68, y + 36, fill=white, line=dark, bend=8)
    elif step in (3, 4):
        foot = y + (30 if step == 3 else 36)
        shape(
            sheet,
            [(x + 96, foot), (x + 128, foot), (x + 134, y + 14), (x + 160, y + 14)],
            line=dark,
            thick=1.6,
            closed=False,
        )
        if step == 3:
            box(sheet, x + 160, y + 6, x + 172, y + 22, fill=dark, bend=2)
        else:
            box(sheet, x + 160, y + 4, x + 200, y + 32, fill=white, line=dark, bend=2)
            box(sheet, x + 154, y + 34, x + 206, y + 39, fill=dark, bend=2)
    elif step == 5:
        box(sheet, x + 130, y + 8, x + 186, y + 44, fill=white, line=dark, bend=3)
        box(sheet, x + 138, y + 30, x + 178, y + 36, line=dark)
        box(sheet, x + 138, y + 30, x + 164, y + 36, fill=dark)
    elif step == 6:
        box(sheet, x + 34, y + 45, x + 76, y + 62, fill=white, line=dark)
        shape(
            sheet,
            [(x + 55, y + 48), (x + 58, y + 57), (x + 50, y + 51), (x + 60, y + 51), (x + 52, y + 57)],
            fill=dark,
        )


def quickstart(sheet: Sheet) -> None:
    """Six numbered panels in two rows, and a table across the page."""
    face, name = Face("Vera", 9, 12), Face("Vera", 10.5, 13)
    sheet.put(48, Face("Vera", 18, 22), (36, "*WX-5 label printer: quick start*"), heading=True, level=1)
    sheet.put(
        64,
        face,
        (
            36,
            "Please read the safety sheet before you plug in the printer. The full manual is on the card "
            "in the box.",
        ),
    )
    steps = (
        (
            "Unpack the printer",
            "Take off the blue tape and the foam. Lift out the power unit, the cable, the test roll and the card "
            "with the software. Keep the box in case you have to send the printer back.",
        ),
        (
            "Put in a roll",
            "Press the green button and open the lid. Lay the roll inside with the labels facing up, and pull out "
            "a hand’s width of paper. Close the lid until it clicks.",
        ),
        (
            "Connect the power",
            "Push the plug into the socket at the back, and then into the wall. The light flashes white for about "
            "ten seconds and then stays on.",
        ),
        (
            "Connect the computer",
            "Use the cable from the box. With a long cable, or with a box of several sockets in between, the "
            "printer may lose the signal.",
        ),
        (
            "Install the software",
            "Open the card on your computer and start the file named Setup. Choose your language and follow the "
            "steps. The computer may ask to start again.",
        ),
        (
            "Print a test label",
            "Hold the round button for three seconds. The printer cuts one label with a star and the date. If the "
            "star is not whole, put the roll in again.",
        ),
    )
    wide, tall, gap = 231, 168, 13.5
    for n, (title, text) in enumerate(steps):
        x0 = 36 + (n % 3) * (wide + gap)
        top = 76 + (n // 3) * (tall + 12)
        box(sheet, x0, top, x0 + wide, top + tall, line=(0.4, 0.4, 0.4), thick=0.8, bend=4)
        sheet.put(top + 20, name, (x0 + 10, f"*{n + 1}*"), (x0 + 26, f"*{title}*"), heading=True, level=2)
        _device(sheet, x0 + 10, top + 31, n + 1)
        flow = Flow(sheet, face, Column(x0 + 10, x0 + wide - 8, top + 99, top + tall))
        flow.text(text)
    y = 76 + 2 * tall + 12 + 22
    sheet.put(y, name, (36, "*What the light tells you*"), heading=True, level=2)
    bottom = table(
        sheet,
        face,
        36,
        (130, 230, 360),
        y + 6,
        (
            ("*Light*", "*Meaning*", "*What to do*"),
            ("White, steady", "ready", "nothing"),
            ("White, flashing", "starting, or taking data", "wait a few seconds"),
            ("Yellow", "the roll is empty, or the lid is open", "put in a roll and close the lid"),
            (
                "Red, flashing",
                "paper is stuck, or the print head is too hot",
                "switch off, take out the paper and wait five minutes",
            ),
        ),
        room=1.8,
        under=(0, 1, 2, 3, 4),
        shade={0: (0.88, 0.9, 0.93)},
    )
    sheet.put(
        bottom + 16,
        face,
        (
            36,
            "*Still stuck?* Ring 0555 042 300 on working days from 8 to 18, or write to help@wexel.example.",
        ),
    )
    sheet.put(
        590, Face("Vera", 7.5, 9), (36, "WX-5 / quick start / EN / 03.2026"), (748, "1"), role="furniture"
    )


# --- 12. the first page of an article: 210 by 276 millimetres, Times, a panel about the article over two columns -


JOURNAL = (595, 782)


def _starred(text: str) -> list:
    """The words of a text in which § stands for an asterisk, which marks bold text otherwise."""
    return [[(run.replace("§", "*"), mark) for run, mark in word] for word in words_of(text)]


def journal(sheet: Sheet) -> None:
    """A narrow panel about the article stands to the left of the abstract, and two justified columns follow. A
    footnote stands under the first."""
    face, small = Face("Times", 9.5, 11.4), Face("Times", 8.5, 10.3)
    x0, x1, inner = 44, 551, 17
    sheet.centre(
        36,
        Face("Times", 8, 10),
        297.5,
        "Journal of Field and Garden Studies 48 (2026) 211–219",
        role="furniture",
    )
    sheet.rule(x0, x1, 44, 1.5)
    title = Face("Times", 16, 19)
    sheet.put(
        72, title, (x0, "Does a strip of wild flowers bring bees into a bean field?"), heading=True, level=1
    )
    sheet.put(91, title, (x0, "A trial on twelve farms over three summers"), heading=True, level=1)
    sheet.put(
        113, Face("Times", 12, 15), (x0, _starred("Nora Lindqvist^1^, Paul Adeyemi^2,§^, Ines Corte^1^"))
    )
    for n, text in enumerate(
        (
            "^1^ _School of Crop Science, University of Vellin, Vellin_",
            "^2^ _Farm Advice Service, 4 Market Place, Orrow_",
        )
    ):
        sheet.put(128 + 10.3 * n, small, (x0, text))
    sheet.rule(x0, x1, 147)
    flow = Flow(sheet, small, Column(x0, 170, 152, 300))
    flow.heading("ARTICLE INFO", face=Face("Times", 9.5, 13))
    flow.text("_Keywords:_", above=4, heading=None)
    for text in ("Broad beans", "Crop yield", "Field margins", "Pollination", "Wild bees"):
        flow.text(text)
    flow.text("_History:_", above=5, heading=None)
    flow.text("Received 3 November 2025")
    flow.text("Accepted 20 January 2026")
    flow = Flow(sheet, Face("Times", 9, 10.8), Column(190, x1, 152, 300), justify=True)
    flow.heading("ABSTRACT", face=Face("Times", 9.5, 13))
    flow.text(
        "Farmers are often told to sow flowers at the edge of a field, because flowers bring bees, and bees bring "
        "a better crop. We tested this on twelve farms that grow broad beans. On six of them a strip six metres "
        "wide was sown with eleven kinds of wild plants, and on the other six the edge was left as grass. Over "
        "three summers we counted the bees on the crop every week, and weighed the beans at harvest. The strips "
        "held four times as many bees as the grass. In the crop itself there were more bees only within forty "
        "metres of the strip, and there the harvest was nine per cent larger. Further into the field we found no "
        "change. A strip pays for itself when no plant stands more than forty metres away from it.",
        above=4,
    )
    sheet.rule(x0, x1, 272)

    wide = (x1 - x0 - inner) / 2
    first, second = (x0, x0 + wide), (x1 - wide, x1)
    flow = Flow(sheet, face, Column(*first, 282, 706), justify=True)
    note = Face("Times", 8, 9.6)
    bold = Face("Times", 10, 12.5)

    def article(flow: Flow, *texts: str) -> None:
        plain = True
        for text in texts:
            if text.startswith("# "):
                flow.heading(f"*{text[2:]}*", 1, face=bold, above=10)
            elif text.startswith("## "):
                flow.heading(f"_{text[3:]}_", 2, above=8)
            else:
                flow.text(_soft(text), indent=0 if plain else 11, above=3 if plain else 0)
                plain = False
                continue
            plain = True

    article(
        flow,
        "# 1. Introduction",
        "A bean flower can set seed without a visitor, but it sets more when a bee has been inside it. In a large "
        "field there are few bees. There is little for them to eat once the crop has flowered, and nowhere for "
        "them to nest. A strip of wild flowers along the edge of the field is meant to give them both (Harrow, "
        "2014; Bell and Osei, 2019).",
        "Earlier work has looked at the strip, and not at the crop. We know that bees come to the strip. We do "
        "not know whether they go from there into the field, or how far. A strip that keeps the bees to itself "
        "might even do harm, because it takes land away from the beans.",
        "This paper asks three ques~tions. Do bees leave the strip for the crop? How far do they go? And is the "
        "gain in beans worth the land that is given up for it?",
        "# 2. Material and methods",
        "## 2.1. The farms",
        "The twelve farms lie within thirty kilo~metres of each other, on heavy soil, between 40 and 110 metres "
        "above the sea. All of them grew the same kind of bean, sown in March at 32 seeds to the square metre. "
        "The fields were between six and nine~teen hec~tares in size. There were no hives within two kilo~metres "
        "of any of them.",
        "The strips were sown in the autumn before the first summer. The seed was a mix~ture of eleven plants "
        "that grow wild in the district, among them corn~flower, red clover and wild carrot. They were cut once a "
        "year, in Septem~ber, and the hay was taken away.",
        "The other six farms kept an edge of grass that was just as wide, and mowed it in the same week. No farmer "
        "was told before the end of the trial what we had counted on the farms of the others. All of them were paid "
        "the same sum for the land.",
    )
    sheet.rule(x0, x0 + 60, 713, 0.4)
    sheet.put(
        723,
        note,
        (x0 + 8, _starred("^§^ Corresponding author. _E-mail:_ p.adeyemi@orrow-advice.example")),
        role="note",
    )
    flow = Flow(sheet, face, Column(*second, 282, 726), justify=True)
    article(
        flow,
        "## 2.2. Counting the bees",
        "On one dry day in every week of June, two people walked slowly along the rows at 5, 20, 40, 80 and 160 "
        "metres from the edge. Each walk took ten minutes. They wrote down every bee that touched a flower, and "
        "caught those which they could not name. In all there were 1,140 walks.",
        "The order of the farms and the direc~tion of the walks were changed from week to week, so that no farm "
        "was always seen in the cool of the morning.",
        "## 2.3. The harvest",
        "In August we cut four plots of two square metres at each dis~tance by hand, before the farmer’s machine "
        "came. The beans were dried for three days at 60 degrees, and then weighed.",
        "# 3. Results",
        "## 3.1. The strips",
        "The strips flow~ered from the last week of May until the end of August. In the first summer they were "
        "thin, and on two farms thistles had to be pulled out by hand. From the second summer on, the ground was "
        "covered and no work was needed.",
        "## 3.2. Bees in the crop",
        "We counted 21,306 bees, of 38 kinds. Six out of ten were bumble bees. At five metres from a strip there "
        "were three times as many bees as at the same dis~tance from grass. At forty metres there were still half "
        "as many again. At eighty metres and beyond, the two groups of farms could not be told apart (Fig. 2).",
        "Cold weather made this dif~ference larger. On days below 15 degrees almost all of the bees in the crop "
        "were within twenty metres of a strip.",
        "Bumble bees flew further than the small wild bees, which we seldom saw more than thirty metres from the "
        "flowers. Honey bees were rare on all of the farms, and made up less than one in a hun~dred of those that "
        "we counted. We found no sign that they drove the others away.",
    )
    sheet.rule(x0, x1, 738, 0.4)
    for n, text in enumerate(
        (
            "https://doi.example/10.5555/jfgs.2026.0211",
            "0022-5555/© 2026 The Authors. Published by Orrow Academic Press.",
        )
    ):
        sheet.put(748 + 9.6 * n, note, (x0, text), role="furniture")


# --- 13. a yearly report: A4, Caladea with headings in Vera Sans, two columns of text and a panel of figures ------

RUST = (0.6, 0.22, 0.1)


def report(sheet: Sheet) -> None:
    """Two ragged columns with a quotation in the second, a tinted panel with large figures at the right, and a table
    across the page. The large figures and the quotation are no headings."""
    face, side = Face("Caladea", 10, 13.4), Face("Vera", 9.5, 13)
    x0, x1 = 48, 547
    with ink(sheet, *RUST):
        sheet.put(74, Face("Caladea", 27, 32), (x0, "*Homes that stay dry*"), heading=True, level=1)
    flow = Flow(sheet, Face("Caladea", 13, 17.5), Column(x0, x1, 84, 160))
    flow.text(
        "_Last year we finished the longest job in our history: forty-six new roofs in Chapel Street and on Fern "
        "Hill. This chapter says what we did, what it cost, and what comes next._"
    )
    top, foot = 148, 566
    columns = Column(x0, x0 + 162, top, foot), Column(x0 + 184, x0 + 346, top, foot)

    def heading(flow: Flow, text: str, above: float = 11) -> None:
        with ink(sheet, *RUST):
            flow.heading(f"*{text}*", 2, face=side, above=above)

    flow = Flow(sheet, face, *columns)
    heading(flow, "The roofs")
    flow.text(
        "The work began in March and ended nine days before the first snow. Each family had scaffolding in front "
        "of its windows for about five weeks. We had planned for three, but the old timber was worse than the "
        "survey had shown, and eleven roofs needed new beams."
    )
    flow.text(
        "Nobody had to move out. Two flats stood empty, and families whose children had examinations could use "
        "them in the daytime.",
        above=5,
    )
    heading(flow, "Repairs")
    flow.text(
        "Members reported 2,310 repairs, about a tenth fewer than in the year before. Most of the difference comes "
        "from the roofs: after October there were only 41 reports of damp."
    )
    flow.text(
        "Small jobs still take too long. A dripping tap waits for 16 days, and we had promised ten. A third joiner "
        "joined the team in January.",
        above=5,
    )
    heading(flow, "New homes")
    flow.text(
        "Twelve flats for older members are being built on the old coal yard. The first of them will be ready next "
        "spring. All can be reached without a step, and four have a room for a carer."
    )
    heading(flow, "What comes next")
    flow.text(
        "In 2026 we turn to the windows. Two hundred and ten flats on Fern Hill still have the panes of 1968, and "
        "the wind comes through them. We have asked three firms for a price."
    )
    flow.text(
        "Rents rise by two per cent in April. That is less than prices have risen, and it pays for the third joiner "
        "and for half of the windows.",
        above=5,
    )
    quote = Face("Caladea", 13.5, 17.5)
    quoted = (
        "_“I have put the buckets_",
        "_back in the shed, and I_",
        "_hope that they will_",
        "_stay there.”_",
    )
    flow.skip(14)
    left, right, y = flow.place(len(quoted) * quote.leading + 20)
    with ink(sheet, *RUST):
        for n, text in enumerate(quoted):
            sheet.put(y + 14 + quote.leading * n, quote, (left, text))
    foot_of_quote = y + 12 + quote.leading * len(quoted)
    sheet.put(foot_of_quote, Face("Vera", 8, 11), (left, "*Ida Kowalska, Chapel Street*"))
    sheet.rule(left, right, y - 4, 1)
    sheet.rule(left, right, foot_of_quote + 7, 1)
    heading(flow, "How we choose", 15)
    flow.text(
        "The members choose the work for each year at their meeting in November. Every flat has one vote. Last year "
        "318 of us came, more than at any time since 1994, and the windows won easily over new sheds for bicycles."
    )

    box(sheet, x0 + 370, top + 2, x1, foot, fill=(0.96, 0.91, 0.87))
    small = Face("Vera", 8.5, 11.5)
    flow = Flow(sheet, small, Column(x0 + 380, x1 - 8, top + 10, foot))
    heading(flow, "The year in figures")
    for number, text in (
        ("46", "new roofs on houses from 1931 to 1968"),
        ("2,310", "repairs reported by our members"),
        ("96 %", "of urgent repairs done within a day"),
        ("16 days", "to mend a dripping tap"),
        ("12", "flats for older members on the way"),
        ("0.9 %", "of our homes empty on 31 December"),
        ("318", "members at the meeting in November"),
    ):
        with ink(sheet, *RUST):
            flow.text(f"*{number}*", face=Face("Caladea", 20, 24), above=6)
        flow.text(text)

    sheet.put(590, side, (x0, "*Income and costs, in thousands of crowns*"), heading=None)
    bottom = table(
        sheet,
        face,
        x0,
        (265, 78, 78, 78),
        596,
        (
            ("", "*2025*", "*2024*", "*Change*"),
            ("Rents", "4,182", "4,065", "117"),
            ("Grants from the county", "610", "240", "370"),
            ("Other income", "95", "88", "7"),
            ("*All income*", "*4,887*", "*4,393*", "*494*"),
            ("Repairs", "1,204", "1,310", "–106"),
            ("Roofs", "1,385", "420", "965"),
            ("Interest and loans paid back", "1,020", "1,066", "–46"),
            ("Staff and office", "742", "719", "23"),
            ("*Left for new homes*", "*536*", "*878*", "*–342*"),
        ),
        ends=(1, 2, 3),
        room=0.9,
        under=(0, 3, 4, 8, 9),
    )
    sheet.put(
        bottom + 12,
        Face("Caladea", 8.5, 11),
        (x0, "The accounts were checked by Bauer and Quist. Any member can read them in full at the office."),
        role="note",
    )
    sheet.put(
        812,
        Face("Vera", 7.5, 10),
        (x0, "Fernhill Housing Cooperative"),
        (262, "Annual report 2025"),
        (536, "11"),
        role="furniture",
    )


PDFS = {
    "exam.pdf": (A4, {"one column, questions with marks at the right": exam}),
    "permit-form.pdf": (A4, {"one column, form with boxes and a table": form}),
    "parents-letter.pdf": (A4, {"one column, letter with a slip": parents}),
    "mill-book.pdf": (
        BOOK,
        {"one column, contents with summaries": book_contents, "two columns, index": book_index},
    ),
    "print-quotation.pdf": (LETTER, {"one column, table with wrapped cells": quotation}),
    "estuary-post.pdf": (
        NEWSPAPER,
        {"four columns, several articles and a box": news, "five columns, advertisements": small_ads},
    ),
    "cast-leaflet.pdf": (landscape(A4), {"three panels, landscape": leaflet}),
    "transmitter.pdf": (LETTER, {"two columns, table across, two tables side by side": datasheet}),
    "school-book.pdf": (BOOK_OF_SCHOOL, {"one column, notes in the right margin, box across": textbook}),
    "by-law.pdf": (LEGAL, {"two languages side by side": bylaw}),
    "label-printer.pdf": (landscape(LETTER), {"six panels in two rows, table below": quickstart}),
    "field-journal.pdf": (JOURNAL, {"panel at the left of the abstract, two columns": journal}),
    "homes-report.pdf": (A4, {"two columns, panel right, table across": report}),
}


def make(folder: Path) -> list[dict]:
    """Write the PDFs into the folder and their labels into its `labels.jsonl`."""
    folder.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, (size, pages) in PDFS.items():
        data, truth = drawn(name, size, pages)
        (folder / name).write_bytes(data)
        rows += truth
    labels.save(folder, "generated", rows)
    return rows


if __name__ == "__main__":
    made = make(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE)
    print(f"{len(made)} pages, {sum(len(row['lines']) for row in made)} lines")
