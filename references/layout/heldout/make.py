"""Draw the generated pages of the held-out half, and write their labels.

CLOSED: this script shows what the pages hold. Do not read it while you work on the reading rules.

Run from the repository root with:  python references/layout/heldout/make.py [FOLDER]

Fifteen pages in eleven PDFs, each drawn by a function of its own from texts invented for it. `drawing.py` in
the folder above has the tools, and the truth comes from the drawing. `Page` adds what printed pages have and
the open half does not: blocks that are drawn in another order than they are read, colours, small capitals,
and words without a space between them in the file, as TeX writes them. There is no clock and no chance in it.
The fonts are those of ReportLab, and Carlito and Caladea from Debian's `fonts-crosextra`.
"""

import re
import sys
from collections.abc import Callable, Iterable
from io import BytesIO
from pathlib import Path

import reportlab
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4, LETTER, landscape
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

HELDOUT = Path(__file__).resolve().parent
sys.path.insert(0, str(HELDOUT.parent))

import labels  # noqa: E402
from drawing import FONTS, SOFT_HYPHEN, Column, Face, Flow, Sheet, _font, width_of, words_of  # noqa: E402

# --- the tools ----------------------------------------------------------------------------------------------

VERA = Path(reportlab.__file__).parent / "fonts"
CROSEXTRA = Path("/usr/share/fonts/truetype/crosextra")
FAMILIES = {
    "Helvetica": ["Helvetica", "Helvetica-Bold", "Helvetica-Oblique", "Helvetica-BoldOblique"],
    "Times": ["Times-Roman", "Times-Bold", "Times-Italic", "Times-BoldItalic"],
    "Courier": ["Courier", "Courier-Bold", "Courier-Oblique", "Courier-BoldOblique"],
    "Vera": [VERA / f"Vera{style}.ttf" for style in ("", "Bd", "It", "BI")],
    "Carlito": [CROSEXTRA / f"Carlito-{style}.ttf" for style in ("Regular", "Bold", "Italic", "BoldItalic")],
    "Caladea": [CROSEXTRA / f"Caladea-{style}.ttf" for style in ("Regular", "Bold", "Italic", "BoldItalic")],
}


def register() -> None:
    """Give `drawing.py` the families, each as it is and in bold: *bold* and _italic_ change from there."""
    for family, styles in FAMILIES.items():
        names = []
        for style in styles:
            if isinstance(style, Path):
                pdfmetrics.registerFont(TTFont(style.stem, str(style)))
            names.append(style.stem if isinstance(style, Path) else style)
        plain, bold, italic, both = names
        FONTS[family] = {"": plain, "*": bold, "_": italic, "^": plain}
        FONTS[f"{family} Bold"] = {"": bold, "*": plain, "_": both, "^": bold}


HEAD, FOOT = -1, 99  # where furniture is read: before the page, or after it


class Page(Sheet):
    """A sheet whose blocks may be drawn in any order. A line is read at the place that `part` had when it was
    drawn, and within a part the first line drawn is read first."""

    def __init__(self, canvas: Canvas, size: tuple[float, float]):
        super().__init__(canvas, size)
        self.part, self._parts = 0.0, []
        self.inks: dict[Face, str] = {}  # the faces that are not black
        self.spaces = True  # or each word is placed by itself, with no space in the file

    def _draw(self, x: float, y: float, words, face: Face, to: float | None) -> float:
        self.canvas.setFillColor(HexColor(self.inks.get(face, "#000000")))
        if self.spaces:
            x = super()._draw(x, y, words, face, to)
        else:
            spread = (
                0 if to is None or len(words) < 2 else (to - x - width_of(words, face)) / (len(words) - 1)
            )
            for n, word in enumerate(words):
                if n:
                    x += pdfmetrics.stringWidth(" ", *_font(word[0][1], face)) + spread
                for text, mark in word:
                    font, size = _font(mark, face)
                    text = text.replace(SOFT_HYPHEN, "")
                    self.canvas.setFont(font, size)
                    rise = 0.33 * face.size if mark == "^" else 0
                    self.canvas.drawString(x, self.height - y + rise, text)
                    x += pdfmetrics.stringWidth(text, font, size)
        self.canvas.setFillColor(HexColor("#000000"))
        return x

    def put(self, y: float, face: Face, *pieces, **label) -> None:
        super().put(y, face, *pieces, **label)
        self._parts.append(self.part)

    def ends(self, y: float, face: Face, x0: float, x1: float, left: str, right: str, **label) -> None:
        """One line with something at each end."""
        self.put(y, face, (x0, left), (x1 - width_of(words_of(right), face), right), **label)

    def small_capitals(self, y: float, face: Face, middle: float, text: str, **label) -> None:
        """A line in small capitals: the first letter of a word is larger, so is a number with its stop."""
        small, space = face._replace(size=0.8 * face.size), 0.3 * face.size
        words = []
        for word in text.split():
            cut = len(word) if word.endswith(".") else 1
            words.append([(part, of) for part, of in ((word[:cut], face), (word[cut:], small)) if part])
        wide = sum(width_of(words_of(part), of) for word in words for part, of in word)
        x = x0 = middle - (wide + space * (len(words) - 1)) / 2
        for word in words:
            for part, of in word:
                x = self._draw(x, y, words_of(part), of, None)
            x += space
        ascent, descent = pdfmetrics.getAscentDescent(FONTS[face.family][""], face.size)
        self.lines.append(labels.line(text, (x0, y - ascent, x - space, y - descent), **label))
        self._parts.append(self.part)

    def fill(self, x0: float, top: float, x1: float, bottom: float, colour: str) -> None:
        self.canvas.setFillColor(HexColor(colour))
        self.canvas.rect(x0, self.height - bottom, x1 - x0, bottom - top, stroke=0, fill=1)
        self.canvas.setFillColor(HexColor("#000000"))

    def read(self) -> list[dict]:
        """The labels, in the order of reading."""
        order = sorted(range(len(self.lines)), key=lambda n: self._parts[n])
        return [self.lines[n] for n in order]


class Run(Flow):
    """Text that runs from column to column. The first is read at the place `part`, the next at one more."""

    def __init__(self, page: Page, part: float, face: Face, *columns: Column, justify: bool = False):
        super().__init__(page, face, *columns, justify=justify)
        self.part = part

    def place(self, height: float) -> tuple[float, float, float]:
        taken = super().place(height)
        self.sheet.part = self.part + self.at
        return taken

    def items(self, texts: Iterable[str], marks: Iterable[str], gap: float = 14, **options) -> None:
        """A list: each text with its number or bullet before it, and its other lines below the first."""
        for mark, text in zip(marks, texts, strict=False):
            self.text(text, number=mark, indent=gap, hang=gap, **options)


Draw = Callable[[Page], None]


def drawn(
    name: str, size: tuple[float, float], pages: Iterable[tuple[str, Draw]]
) -> tuple[bytes, list[dict]]:
    """A PDF and the labels of its pages, each given as its layout and the function that draws it. It is
    compressed, so that a search through the files of the repository finds none of its text. With another zlib
    the bytes differ, and the page stays the same."""
    buffer, rows = BytesIO(), []
    canvas = Canvas(buffer, pagesize=size, invariant=1, pageCompression=1)
    for layout, draw in pages:
        page = Page(canvas, size)
        draw(page)
        canvas.showPage()
        rows.append((layout, page.read()))
    canvas.save()
    data = buffer.getvalue()
    return data, [
        labels.page(name, data, number, "generated", layout, "", lines)
        for number, (layout, lines) in enumerate(rows, start=1)
    ]


# --- g1: a newsletter: letter size, three columns that some articles cross ----------------------------------

NEWS, NEWS_SMALL = Face("Carlito", 10.2, 13), Face("Carlito", 9.5, 12)
NEWS_HEAD, NEWS_TITLE = Face("Carlito Bold", 13, 16), Face("Carlito Bold", 18, 24)
TEAL = "#0b6e6e"
THIRDS = ((45, 205), (226, 386), (407, 567))


def _newsletter(page: Page, number: int) -> None:
    page.inks[NEWS_HEAD] = TEAL
    page.part = FOOT
    small = Face("Carlito", 8.5, 11)
    page.ends(
        760,
        small,
        45,
        567,
        "Tarn Valley Energy Cooperative, 3 Chapel Road, Tarn",
        str(number),
        role="furniture",
    )
    page.rule(45, 567, 748, 0.4)


def news_front(page: Page) -> None:
    """The box at the right is drawn first, then the article below, then the leading one, then the name."""
    _newsletter(page, 1)
    page.fill(399, 112, 575, 570, "#e8f2f1")
    box = Run(page, 5, NEWS, Column(407, 567, 120, 570))
    box.heading("In this issue", 2, face=NEWS_HEAD, above=0)
    for title in ("Your questions answered", "The accounts in short", "Helpers wanted"):
        x0, x1, top = box.place(15)
        page.ends(top + 11, NEWS, x0, x1, title, "2")
    box.heading("Dates for your diary", 2, face=NEWS_HEAD, above=14)
    for date in (
        "*14 October.* Open evening at the substation, 7 pm",
        "*2 November.* Walk to Hallow Ridge, 2 pm, from the chapel car park",
        "*19 November.* Talk in the village hall: heat pumps in old houses, 7.30 pm",
        "*6 December.* The office is closed all day for the move to the back room",
        "*14 March.* Yearly meeting and vote on the accounts",
    ):
        box.text(date, above=4)
    box.heading("The summer in numbers", 2, face=NEWS_HEAD, above=14)
    box.text(
        "The two older turbines made 164 megawatt hours between June and August, a little less than last "
        "summer. The best day was 9 August, and the worst was the whole second week of July."
    )

    page.rule(45, 567, 584, 1.2)
    page.part = 6
    page.put(607, NEWS_TITLE, (45, "Street lamps go dark at midnight"), heading=True, level=1)
    lamps = Run(page, 7, NEWS, *(Column(*third, 616, 734) for third in THIRDS))
    lamps.text(
        "From the first of November the lamps on Chapel Road, Mill Row and the lower part of Station Hill go "
        "out at midnight and come on again at five. The parish asked for the trial after last winter's bills."
    )
    for paragraph in (
        "The cooperative fitted the new switches without charge. Each lamp can be set by itself, so the one "
        "at the bus shelter and the two by the surgery stay on all night.",
        "The trial runs until the end of March. The parish then counts what was saved, asks the police what "
        "they have noticed, and puts both before a public meeting.",
        "Nothing changes on the main road, which belongs to the county. Its lamps were replaced two years "
        "ago and use a third of what they did.",
        "If a lamp near you is out at the wrong time, note the number on the post and ring the office. It is "
        "on a small yellow plate, at about the height of your shoulder.",
    ):
        lamps.text(paragraph, indent=10)

    page.part = 2
    title = Face("Carlito Bold", 25, 28)
    page.put(142, title, (45, "New turbine turns for the"), heading=True, level=1)
    page.put(170, title, (45, "first time on Hallow Ridge"), heading=True, level=1)
    page.put(188, NEWS, (45, "_By Ines Marlow, project manager_"))
    page.fill(45, 198, 386, 276, "#cfe3ee")
    hill = page.canvas.beginPath()
    hill.moveTo(45, page.height - 276)
    for x, y in ((45, 252), (130, 238), (215, 246), (300, 226), (386, 244), (386, 276)):
        hill.lineTo(x, page.height - y)
    page.canvas.setFillColor(HexColor("#6f8f5a"))
    page.canvas.drawPath(hill, stroke=0, fill=1)
    page.canvas.setLineWidth(2)
    for x0, y0, x1, y1 in (
        (300, 228, 300, 212),
        (300, 212, 300, 200),
        (300, 212, 290, 219),
        (300, 212, 310, 219),
    ):
        page.canvas.line(x0, page.height - y0, x1, page.height - y1)
    picture = "_The last blade goes up on 29 August, the first calm day in two weeks. Photo: Sue Abbott_"
    page.put(286, Face("Carlito", 8.8, 11), (45, picture))
    lead = Run(page, 3, NEWS, Column(*THIRDS[0], 298, 572), Column(*THIRDS[1], 298, 572))
    lead.text(
        "At ten past four on the second of September the blades of our third turbine began to move. About "
        "sixty members had walked up the ridge to watch, and most of them had brought a flask."
    )
    lead.text(
        "The machine is second-hand. It stood for eleven years on a farm in Jutland, and came here in nine "
        "lorry loads in June. A crew of five put it together in seventeen days. Two of those were lost to "
        "wind, which, as somebody pointed out, was at least the right kind of problem.",
        indent=10,
    )
    lead.text(
        "It will make enough electricity for about four hundred homes. That is a third more than the two "
        "older turbines together, because the new tower is taller and the wind is steadier up there.",
        indent=10,
    )
    lead.heading("What happens next", 2, face=NEWS_HEAD, above=9)
    lead.text(
        "For six weeks the turbine runs under test. An engineer from the maker comes every Thursday, and "
        "during those visits it will stand still for an hour or two. Please do not ring the office when you "
        "see it stop."
    )
    lead.text(
        "When the test is over, the grid company signs the papers and the meter starts to count. We expect "
        "this in the last week of October. The first payment to members follows in the spring.",
        indent=10,
    )
    lead.heading("Walks to the site", 2, face=NEWS_HEAD, above=9)
    lead.text(
        "Derek Sholto leads a walk on the first Sunday of each month. Meet at the chapel car park at two "
        "o'clock. Dogs are welcome on a lead, because of the sheep."
    )

    page.part = 1
    name = Face("Carlito Bold", 44, 44)
    page.inks[name] = TEAL
    page.put(76, name, (44, "The Meter"), heading=None)
    page.rule(45, 567, 86, 1.2)
    page.ends(
        98, NEWS_SMALL, 45, 567, "News from the Tarn Valley Energy Cooperative", "Autumn 2025, issue 31"
    )


def news_back(page: Page) -> None:
    """Three columns of questions above two columns of short pieces, with a table in one of them. The lower
    half is drawn before the upper."""
    _newsletter(page, 2)
    page.part = HEAD
    page.ends(42, NEWS_SMALL, 45, 567, "The Meter", "Autumn 2025", role="furniture")
    page.rule(45, 567, 48, 0.4)

    page.rule(45, 567, 430, 1.2)
    left = Run(page, 6, NEWS, Column(45, 296, 440, 744))
    left.heading("The accounts in short", 1, face=NEWS_TITLE, above=0)
    left.text(
        "The first half of the year was windy, and sales were better than planned. The repair of the gearbox "
        "in February took most of the difference."
    )
    left.text("*January to June 2025*", above=9, heading=None)
    x0, x1, top = left.place(5 * 14 + 4)
    rows = (
        ("Electricity sold", "£48,210"),
        ("Grant for the new lane", "£6,000"),
        ("Repairs", "–£9,475"),
        ("Rent, insurance and wages", "–£21,340"),
        ("*Left over*", "*£23,395*"),
    )
    for n, (name, amount) in enumerate(rows):
        page.row(top + 12 + 14 * n, NEWS, [(x0, name), (x1 - 30, amount)], ends=(1,))
    page.rule(x0, x1 - 30, top + 12 + 14 * 3 + 3.5, 0.4)
    left.text(
        "The board proposes to put twenty thousand pounds aside for the next gearbox. Members vote on it at "
        "the yearly meeting in March.",
        above=9,
    )
    left.text(
        "The full accounts are at the office from the middle of February. They run to thirty pages, and the "
        "treasurer is glad to explain any of them.",
        indent=10,
    )

    right = Run(page, 7, NEWS, Column(316, 567, 440, 744))
    right.heading("Helpers wanted", 1, face=NEWS_TITLE, above=0)
    right.text(
        "We need three people for the stall at the apple fair on 18 October. The work is light: you hand out "
        "leaflets, and you answer the question about birds."
    )
    right.text(
        "Someone who can draw would also be welcome. The map on the board at the chapel car park has faded, "
        "and nobody can find the ridge on it.",
        indent=10,
    )
    right.text("*Moira Tennant*", above=8)
    right.text("moira@tarnvalley.example")
    right.text("01632 960 118")
    right.heading("Thank you", 1, face=NEWS_TITLE, above=12)
    right.text(
        "To Ken and Sue Abbott, who gave the crane crew beds for seventeen nights; to the school, for the "
        "banner; and to whoever left a sack of potatoes at the gate."
    )

    asked = Run(page, 3, NEWS, *(Column(*third, 112, 418) for third in THIRDS))
    for question, answer in (
        (
            "Can I join if I rent my home?",
            "Yes. Membership belongs to the person and not to the house. When you move within the valley you "
            "take it with you, and when you move away you may keep it or sell it back.",
        ),
        (
            "What does a share cost?",
            "Fifty pounds, as it has since the beginning. Nobody may hold more than two hundred shares, and "
            "everyone has one vote, whatever they hold.",
        ),
        (
            "Why did my bill go up?",
            "The cooperative sells its electricity to the grid and does not set your bill. What you get from "
            "us is the yearly payment on your shares. Your supplier can tell you about the price.",
        ),
        (
            "Do the turbines harm birds?",
            "We have searched the ground under the two older towers every week since 2016. In that time we "
            "found eleven birds. The county's bird club has the full list, and walks the site with us twice "
            "a year.",
        ),
        (
            "Who repairs the lane?",
            "We do, from the cattle grid upwards. The lower part belongs to the county, and the potholes by "
            "the quarry gate are on its list for November.",
        ),
        (
            "Will there be a fourth turbine?",
            "Not on the ridge. There is room for one more, but the line down to the village could not carry "
            "what it makes. A new line would cost more than the turbine.",
        ),
        (
            "What if the wind does not blow?",
            "Then we sell nothing, and you notice nothing. Your light comes from the grid like everyone "
            "else's. In an average year the blades turn on about three hundred days.",
        ),
        (
            "Can I give shares to my children?",
            "Yes, from the age of sixteen. The office has a form for it, which needs both signatures. The "
            "payment then goes to them and not to you.",
        ),
        (
            "How loud are they?",
            "At the nearest house, which is 640 metres away, about as loud as a refrigerator in the next "
            "room. We measured it in four different winds. You are welcome to come and listen.",
        ),
        (
            "May I see the accounts?",
            "Any member may, at the office, in the four weeks before the yearly meeting. A short version is "
            "printed below.",
        ),
    ):
        asked.heading(f"*{question}*", 0, heading=None, above=9)
        asked.text(answer)

    page.part = 1
    page.put(70, NEWS_TITLE, (45, "Your questions answered"), heading=True, level=1)
    intro = Run(page, 2, NEWS, Column(45, 567, 78, 106))
    intro.text(
        "More than forty members came to the summer meeting, and the questions went on until the caretaker "
        "turned the heating off. These are the ten that were asked most often. The answers are by the board."
    )


# --- g2: a paper as a society's journal prints it: A4, Times, a narrow gutter, no spaces in the file --------

PAPER, PAPER_NOTE = Face("Times", 9.6, 11.5), Face("Times", 7.8, 9.4)
PAPER_BOLD, PAPER_TINY = Face("Times Bold", 8.8, 10.4), Face("Times", 7, 9)
PAPER_LEFT, PAPER_RIGHT = (48, 289), (306, 547)
JOURNAL = "JOURNAL OF FIELD ACOUSTICS, VOL. 12, NO. 3, SEPTEMBER 2025"
DIVISIONS = {
    word.replace("-", ""): word.replace("-", SOFT_HYPHEN)
    for word in (
        "an-other be-fore be-tween build-ings build-ing cor-ners count-ed count-ing de-pends eas-i-ly "
        "eve-ning eve-nings every-thing gar-dens high-est im-prove-ment lis-tened loud-er loud-ness "
        "mem-o-ry meth-od me-tres mi-cro-phone mi-cro-phones miss-ing morn-ing neigh-bours num-ber num-bers "
        "ob-serv-er ob-serv-ers over-looked par-ties peo-ple play-ground pri-ma-ry pro-gram "
        "pro-tect-ing quick-ly quiet-er re-cord-er re-cord-ers re-cord-ings re-mains re-paired sel-dom "
        "sec-onds sep-a-rate-ly some-body straight stretch-es sum-mer sun-set sup-port-ed to-geth-er "
        "trained two-thirds un-der usu-al-ly vol-un-teer vol-un-teers whole-ly with-out writ-ten"
    ).split()
}


def soft(text: str) -> str:
    """The text, with the places where its longer words may be divided."""
    return re.sub(r"[a-z]+", lambda word: DIVISIONS.get(word[0], word[0]), text)


class Article(Run):
    """The columns of a paper: justified, each paragraph with its first line set in."""

    def say(self, text: str, **options) -> None:
        self.text(soft(text), **({"indent": 9} | options))

    def section(self, text: str) -> None:
        """A heading in small capitals over the middle of its column, with two lines of text below it."""
        self.skip(9)
        if self.y + 38 > self.columns[self.at].bottom and self.at + 1 < len(self.columns):
            self.at += 1
            self.y = self.columns[self.at].top
        x0, x1, top = self.place(15)
        self.sheet.small_capitals(top + 9, self.face, (x0 + x1) / 2, text, heading=True, level=1)

    def subsection(self, text: str) -> None:
        self.heading(f"_{text}_", 2, face=PAPER._replace(leading=14), above=5)


def paper_first(page: Page) -> None:
    """A title over both columns, three authors side by side, and the publisher's mark at the foot."""
    page.spaces = False
    page.part = HEAD
    page.ends(36, PAPER_TINY, 48, 547, JOURNAL, "211", role="furniture")
    page.part = 0
    title, small = Face("Times", 21, 25), Face("Times", 8.8, 10)
    page.centre(78, title, 297.5, "Counting Swifts from the Roof:", heading=True, level=1)
    page.centre(103, title, 297.5, "Microphones Against the Human Ear", heading=True, level=1)
    for middle, name, institute, place, mail in (
        (124, "Lena Ostrowe", "Field Station Morven", "Eastmere", "l.ostrowe@morven.example"),
        (
            297.5,
            "Tomas Achterberg",
            "Department of Zoology",
            "University of Eastmere",
            "t.a@eastmere.example",
        ),
        (471, "Priya Nandakumar", "Hollin Instruments", "Marsh End", "priya@hollin.example"),
    ):
        page.centre(130, Face("Times", 10.6, 13), middle, name)
        page.centre(142, small, middle, f"_{institute}_")
        page.centre(152, small, middle, place)
        page.centre(162, Face("Courier", 7.6, 10), middle, mail)

    text = Article(
        page, 1, PAPER, Column(*PAPER_LEFT, 184, 742), Column(*PAPER_RIGHT, 184, 778), justify=True
    )
    text.say(
        "_Abstract_—Swifts nest under roofs and are seldom seen at rest, so they are usually counted by "
        "people who watch the roofs at dusk. We set four small recorders on a school roof and counted the "
        "screams of passing birds for seven evenings, while three observers counted by eye. The recorders "
        "found nine out of ten parties that the observers saw, and some that they missed. A recorder costs "
        "less than two evenings of a trained observer.",
        face=PAPER_BOLD,
    )
    text.say("_Index Terms_—Bird counts, field recordings, swifts, towns.", face=PAPER_BOLD, above=5)
    text.section("I. INTRODUCTION")
    text.say(
        "The common swift spends most of its life in the air. It lands only to breed, in holes under the "
        "eaves of old buildings, and enters them so fast that the nest is easily overlooked [1]. When a roof "
        "is repaired, the holes are often closed by people who never knew that they were in use."
    )
    text.say(
        "Counting is the first step in protecting them. The usual method asks an observer to stand in the "
        "street for the last hour before dark and to note each party of birds that passes low over the roofs "
        "[2]. The method is cheap when volunteers do it, but it depends on good weather, on good eyes, and "
        "on somebody being free in July."
    )
    text.say(
        "Swifts are loud. Low parties scream as they pass, and the sound carries well over a hundred metres. "
        "This paper asks whether a recorder on the roof can take the place of the observer in the street."
    )
    text.subsection("A. Earlier Work")
    text.say(
        "Recorders have been used for bats, owls and seabirds for many years [3]. For swifts there is one "
        "earlier study, which placed a single microphone in a nest box and listened for chicks [4]. It did "
        "not count the birds outside."
    )
    text.subsection("B. Plan of the Paper")
    text.say(
        "Section II describes the school, the recorders and the people. Section III compares what they "
        "counted, and Section IV says when a recorder is worth its price."
    )
    text.section("II. METHOD")
    text.subsection("A. The Site")
    text.say(
        "The work was done at a primary school in Eastmere, a brick building of two storeys with a slate "
        "roof. Eleven nests were known from the year before. The nearest busy road is 400 m away, and the "
        "playground is empty in the evening."
    )
    text.say(
        "All counting was done between 9 and 18 July 2024, when the young birds are nearly ready to fly and "
        "the parties are largest. Three evenings in this time were left out, two for the wind and one for a "
        "football match."
    )
    text.subsection("B. The Recorders")
    text.say(
        "Four recorders were fixed to the ridge of the roof, 12 m apart. Each has one microphone in a "
        "plastic dome and writes to a memory card from an hour before sunset until half an hour after it. "
        "The clocks were set together every morning."
    )
    text.say(
        "A short program marks every stretch of sound between 4 and 8 kHz that is at least 10 dB louder than "
        "the minute before. Stretches less than two seconds apart are joined. What remains is called a "
        "_pass_ in this paper."
    )
    text.subsection("C. The Observers")
    text.say(
        "Three observers stood at the corners of the playground. They wrote down the time of each party and "
        "the number of birds in it, and did not speak to each other until the evening was over. A party was "
        "counted when two of them had seen it."
    )
    text.say(
        "Two of the observers had counted swifts for more than ten years. The third had been taught for one "
        "evening, as a volunteer would be."
    )
    text.subsection("D. Matching the Two Counts")
    text.say(
        "Each party that the observers noted was compared with the passes of the recorders. A party and a "
        "pass were taken for the same event when they began within five seconds of each other. The limit was "
        "chosen on the first evening and not changed. When two passes lay within five seconds of one party, "
        "the louder one was taken."
    )
    text.say(
        "The clocks of the observers were checked against the clock of the recorders at the start and at the "
        "end of every evening. The largest difference was one second."
    )
    text.say(
        "To learn how often a match comes about by chance, we moved the times of all parties by ten minutes "
        "and compared again. Eleven of the 214 parties then found a pass. The true number of matches is "
        "therefore a little lower than the numbers given below, but not by much."
    )
    text.subsection("E. What Disturbed the Recordings")
    text.say(
        "Bells, sirens and a lawn mower were marked by hand and left out, together with the minute before "
        "and the minute after. This took four minutes for each evening."
    )
    text.say(
        "Blackbirds sing below 4 kHz and were not mistaken for swifts. A starling that lives nearby and "
        "copies swifts was found seven times in the list of passes. We left it there, because a program in "
        "another town could not know it."
    )
    page.rule(48, 118, 752, 0.4)
    note = Article(page, 1.5, PAPER_NOTE, Column(*PAPER_LEFT, 756, 790), justify=True)
    note.say(
        "Manuscript received 3 March 2025; revised 20 June 2025. This work was supported by the Eastmere "
        "Nature Fund.",
        role="note",
    )
    page.part = FOOT
    mark = "0000-0000/25/$31.00 © 2025 Society for Field Acoustics"
    page.centre(814, PAPER_TINY, 297.5, mark, role="furniture")


def paper_second(page: Page) -> None:
    """A figure over both columns with its caption, an equation, a table in one column, and the references."""
    page.spaces = False
    page.part = HEAD
    page.ends(36, PAPER_TINY, 48, 547, "212", JOURNAL, role="furniture")
    page.canvas.setLineWidth(1.1)
    for n in range(166):  # what the recorder heard, as bars around a line
        loud = 3 + 21 * ((n * n * 7 + n * 13) % 29) / 29 * (1 if (n // 11) % 3 == 1 else 0.25)
        page.canvas.line(50 + 3 * n, page.height - 86 - loud, 50 + 3 * n, page.height - 86 + loud)
    page.frame(48, 58, 547, 114)
    caption = Run(page, 0, PAPER_NOTE, Column(48, 547, 120, 142))
    caption.text(
        "Fig. 1. Loudness at the third recorder for ten minutes of the evening of 11 July. Each group of "
        "tall bars is one party of swifts that passed low over the roof. The short bars between them are the "
        "traffic on the ring road."
    )
    text = Article(
        page, 1, PAPER, Column(*PAPER_LEFT, 156, 604), Column(*PAPER_RIGHT, 300, 604), justify=True
    )
    text.section("III. RESULTS")
    text.subsection("A. Passes and Parties")
    text.say(
        "In seven evenings the observers noted 214 parties and the recorders 236 passes. Of the parties, 193 "
        "had a pass within five seconds. Table I gives the numbers for each evening."
    )
    text.say(
        "The 21 parties without a pass were small. Fourteen of them were single birds, which seldom scream. "
        "The 43 passes without a party came mostly from the side of the roof that no observer could see."
    )
    text.subsection("B. How Many Birds")
    text.say(
        "The loudness of a pass grows with the number of birds in it. For the parties seen by all three "
        "observers, the best straight line is"
    )
    x0, x1, top = text.place(24)
    page.ends(top + 15, PAPER, x0 + 74, x1, "_n_ = 0.42 _L_ – 19.6", "(1)")
    text.say(
        "where _n_ is the number of birds and _L_ the highest level in decibels. The line explains two "
        "thirds of the spread. It fails for parties of more than twelve birds, whose voices can no longer be "
        "told apart.",
        indent=0,
    )
    text.subsection("C. What It Costs")
    text.say(
        "A recorder costs 85 euros and lasts for several summers. The batteries for one week cost four "
        "euros. Looking through the passes of one evening takes twenty minutes. An observer needs two hours "
        "for each evening, with the way there and back, and can watch one roof at a time."
    )
    text.say(
        "For a town of fifty thousand people we estimate that twelve recorders, moved every week, would "
        "cover all the streets with old roofs in one summer. The bird club, with its nineteen volunteers, "
        "has needed five summers for the same streets."
    )
    text.section("IV. DISCUSSION")
    text.say(
        "The recorders did as well as the observers on every evening but one. On 14 July it rained, and the "
        "drops on the domes hid the quieter parties. A roof of foam over each dome would help."
    )
    text.say(
        "Observers still do one thing that a recorder cannot: they see a bird enter its hole. We therefore "
        "advise using recorders to find the streets that matter, and people to find the nests."
    )
    text.say(
        "The screams of swifts differ from town to town less than we had feared. The same program, with the "
        "same limits, worked on recordings from two other places."
    )
    text.section("V. CONCLUSION")
    text.say(
        "Four recorders, left alone for a week, counted swifts as completely as three trained observers. The "
        "recordings and the program are available from the authors."
    )
    text.section("ACKNOWLEDGMENT")
    text.say(
        "We thank the caretaker of the school, who let us onto the roof, and the neighbours, who kept their "
        "windows shut."
    )
    text.section("REFERENCES")
    text.items(
        (
            "A. Kell and D. Moran, “Swifts under city roofs,” _Urban Birds_, vol. 8, pp. 14–29, 2011.",
            "Eastmere Bird Club, _How to Count Swifts_, 3rd ed. Eastmere, 2018.",
            "J. Fenn, “Ears in the dark: ten years of recorders,” _J. Field Acoust._, vol. 4, no. 1, "
            "pp. 3–21, 2017.",
            "R. Oduya, “Listening to a nest box,” _Swift News_, no. 41, pp. 6–9, 2019.",
        ),
        ("[1]", "[2]", "[3]", "[4]"),
        face=PAPER_NOTE,
    )
    page.part = 1.5  # between the two columns of text: the table is at the top of the second
    middle, cells = sum(PAPER_RIGHT) / 2, Face("Times", 8.4, 10.6)
    page.centre(163, PAPER_NOTE, middle, "TABLE I", heading=None)
    page.small_capitals(173, PAPER_NOTE, middle, "PARTIES AND PASSES ON SEVEN EVENINGS", heading=None)
    page.rule(322, 531, 178, 0.8)
    for n, (evening, *counts) in enumerate(
        (
            ("Evening", "Parties", "Passes", "Both"),
            ("9 July", "31", "33", "28"),
            ("10 July", "26", "30", "24"),
            ("11 July", "42", "47", "39"),
            ("14 July", "18", "22", "15"),
            ("15 July", "35", "36", "31"),
            ("17 July", "29", "32", "26"),
            ("18 July", "33", "36", "30"),
            ("All", "214", "236", "193"),
        )
    ):
        at = [(326, evening), *zip((428, 478, 526), counts, strict=True)]
        page.row(188 + 11 * n + (4 if n else 0) + (4 if n == 8 else 0), cells, at, ends=(1, 2, 3))
    for y, thick in ((192, 0.4), (273, 0.4), (288, 0.8)):
        page.rule(322, 531, y, thick)


# --- g3: a yearly review: A4, headings beside their text, then two columns with a table below ---------------

REVIEW, REVIEW_HEAD = Face("Caladea", 10.6, 14.6), Face("Helvetica Bold", 10.6, 13)
REVIEW_TITLE, REVIEW_SMALL = Face("Helvetica Bold", 25, 30), Face("Helvetica", 8, 11)
RUST = "#a6401b"


def _review(page: Page, number: int) -> None:
    page.inks[REVIEW_HEAD] = page.inks[REVIEW_TITLE] = RUST
    page.part = FOOT
    page.put(
        806,
        REVIEW_SMALL,
        (48, "Orrin Mountain Rescue"),
        (190, "Annual review 2025"),
        (547 - width_of(words_of(str(number)), REVIEW_SMALL), str(number)),
        role="furniture",
    )


def review_sideheads(page: Page) -> None:
    """Each heading stands in the margin at the left of its own text. The texts are drawn first."""
    _review(page, 4)
    page.part = 0
    page.put(92, REVIEW_TITLE, (190, "The year in the hills"), heading=True, level=1)
    lead = Run(page, 1, Face("Caladea", 13, 18.5), Column(190, 547, 108, 190))
    lead.text(
        "The team was called out 61 times in 2025, nine times more than in the year before. Nobody on the "
        "team was hurt, and everyone we went to look for was found."
    )
    sections = (
        (
            "Call-outs",
            "Most calls came between two and six in the afternoon, when walkers who set out late begin to "
            "count the hours of light. August was the busiest month, with eleven calls, and February the "
            "quietest, with one. The longest search began on a Friday evening in October and ended at noon "
            "on the Sunday, eight kilometres from the place where it had started.",
            "Four calls were false alarms. We would rather come for nothing than not be called, and we tell "
            "people so.",
        ),
        (
            "Who we went to help",
            "Just over half were hill walkers. Nine were climbers, six were cyclists, and five were people "
            "who live in the valley and had gone out to look for a dog, a sheep or a neighbour. The youngest "
            "was four and the oldest eighty-eight. The most common injury was a broken ankle, as in every "
            "year since we began to keep a list.",
        ),
        (
            "Training and new members",
            "The team trained on 38 evenings and six weekends. Three probationers became full members in "
            "May, and two more began in September. We now have 34 members who can be called, of whom nine "
            "are women. Every member took the new first-aid course, which lasts two days instead of one.",
            "Two members passed the examination for dog handlers. Their dogs, Bracken and Moss, passed as "
            "well.",
        ),
        (
            "Vehicles and the base",
            "The older of our two vehicles failed its test in March and was sold. A gift from the Caldow "
            "family paid for two thirds of a new one, which carries a stretcher, four people and all the "
            "ropes. The roof of the base was repaired before the winter, and the drying room at last has a "
            "door that shuts.",
        ),
        (
            "What went wrong",
            "In June the radio of the second vehicle failed on the pass, and for forty minutes nobody at the "
            "base knew where its crew was. We have agreed since then that a crew without a radio goes back "
            "to the last place where it worked, and waits there. The rule is simple, and we have practised "
            "it twice.",
        ),
        (
            "The year to come",
            "In 2026 the team will be sixty years old. There will be an open day at the base in May, a book "
            "of photographs, and no speeches.",
        ),
    )
    text, beside = Run(page, 0, REVIEW, Column(190, 547, 196, 780)), []
    for part, (head, *paragraphs) in enumerate(sections, start=1):
        text.skip(17)
        beside.append((part, head, text.y))
        text.part = 2 * part + 1
        for n, paragraph in enumerate(paragraphs):
            text.text(paragraph, above=5 if n else 0)
    for part, head, top in beside:
        page.rule(48, 547, top - 5, 0.4)
        Run(page, 2 * part, REVIEW_HEAD, Column(48, 168, top, top + 40)).text(head, heading=True, level=2)


def review_table(page: Page) -> None:
    """Two columns, a saying set large in one, and a ruled table over both with its note."""
    _review(page, 5)
    page.part = 5
    page.put(536, REVIEW_HEAD, (48, "Call-outs by quarter, and who needed help"), heading=None)
    small = Face("Helvetica", 9, 12)
    edges = (48, 236, 298, 360, 422, 484, 547)
    rows = (
        ("", "Calls", "Walkers", "Climbers", "Cyclists", "Others", "Hours"),
        ("January to March", "8", "4", "2", "0", "2", "212"),
        ("April to June", "14", "8", "2", "2", "2", "305"),
        ("July to September", "25", "14", "4", "3", "4", "498"),
        ("October to December", "14", "7", "1", "1", "5", "641"),
        ("*The year*", "*61*", "*33*", "*9*", "*6*", "*13*", "*1,656*"),
    )
    page.fill(48, 546, 547, 566, "#f3e4dc")
    for n, (name, *numbers) in enumerate(rows):
        y = 560 + 20 * n
        cells = list(zip((230, 292, 354, 416, 478, 541), numbers, strict=True))
        if name:
            page.row(y, small, [(54, name), *cells], ends=range(1, 7))
        else:
            page.row(y, small, [(x, f"*{text}*") for x, text in cells], ends=range(6))
    page.canvas.setLineWidth(0.5)
    page.canvas.grid(edges, [page.height - 546 - 20 * n for n in range(7)])
    page.part = 6
    note = Run(page, 6, REVIEW_SMALL, Column(48, 547, 672, 700))
    note.text(
        "Hours are those of all members together, from the call to the return to the base. Others are farm "
        "workers, people who live in the valley, and false alarms.",
        role="note",
    )

    text = Run(page, 0, REVIEW, Column(48, 283, 60, 452), Column(312, 547, 60, 512))
    head = Face("Helvetica Bold", 14, 18)
    page.inks[head] = RUST
    text.heading("What it cost", 1, face=head, above=0)
    text.text(
        "The team has no paid staff. Its costs are fuel, insurance, equipment and the base, and in 2025 they "
        "came to £86,400. That is £1,416 for each call, or a little more than fifty pounds for each hour "
        "that a member spent on the hill."
    )
    text.text(
        "We charge nobody for a rescue. The money comes from collecting boxes, from two legacies, and from "
        "the 1,204 people who give something every month.",
        indent=12,
    )
    text.heading("What we bought", 1, face=head, above=14)
    text.items(
        (
            "a stretcher that two people can carry folded",
            "twelve radios, which work in the glen as well as on the ridge",
            "a second set of ropes, because the first was seven years old",
            "a kettle, given by a grateful scout group from Leeds",
        ),
        "••••",
        12,
        above=2,
    )
    text.heading("What we could not buy", 1, face=head, above=14)
    text.text(
        "A drone with a heat camera costs as much as a small car. Two teams near us have one, and both lent "
        "it to us last year. We have begun to save for our own and hope to have it by the summer of 2027."
    )
    text.text(
        "Until then the old way must do: a line of people, an arm's length apart, who walk slowly and shout.",
        indent=12,
    )
    text.heading("When the telephone rings", 1, face=head, above=14)
    text.text(
        "The police take the call and ring our duty officer, who has twenty minutes to decide how many "
        "people are needed and where they should meet. The message then goes to every telephone in the team "
        "at once. On a weekday about fifteen can come, and on a Sunday nearly all."
    )
    saying = Face("Caladea", 16, 21)
    page.inks[saying] = RUST
    text.text("_“We had been shouting for an hour when we saw the lamps.”_", face=saying, above=14)
    text.text("A walker found on Meall Dearg in October", face=REVIEW_SMALL, above=4)
    text.text(
        "The first group leaves within half an hour, whatever the weather. A second follows with the "
        "stretcher, and a third stays at the base with the radio and the maps.",
        above=14,
    )
    text.heading("Thank you", 1, face=head, above=14)
    text.text(
        "To the farmers who left their gates open and their yard lights on; to the crew of the coastguard's "
        "helicopter; to the employers who let people go in the middle of a shift; and to the bakery in "
        "Orrin, which has never once sent a bill for the rolls."
    )
    text.text("*Every one of you was part of the team.*", above=8)


# --- g4: a leaflet to be folded in three: A4 on its side ----------------------------------------------------

LEAFLET, LEAFLET_HEAD = Face("Helvetica", 10, 13.6), Face("Helvetica Bold", 14.5, 19)
PANELS = ((32, 250), (312, 530), (592, 810))
PLUM = "#6b2d73"


def leaflet_inside(page: Page) -> None:
    """Three panels with wide gaps where the sheet is folded. The last panel is drawn first."""
    page.inks[LEAFLET_HEAD] = PLUM
    third = Run(page, 2, LEAFLET, Column(*PANELS[2], 40, 380))
    third.heading("When something is wrong", 1, face=LEAFLET_HEAD, above=0)
    for paragraph in (
        "*It whistles.* The mould is loose. Take it out and put it in again. If it still whistles after a "
        "day, the tube may be too short, and we can change it while you wait.",
        "*There is no sound.* Change the battery. Look for wax in the tube, and pull it out with the thin "
        "wire that came in the box.",
        "*Voices sound like a tin.* This is usual at first. Give it another week, then ring us.",
    ):
        third.text(paragraph, above=4)
    third.heading("Repairs", 1, face=LEAFLET_HEAD, above=14)
    third.text(
        "Repairs are free. Bring the aid and its brown book. On Tuesday and Friday mornings you do not need "
        "an appointment. If you cannot come, post it in the padded envelope, and we send it back within a "
        "week."
    )
    page.fill(584, 398, 818, 512, "#efe4f1")
    box = Run(page, 3, LEAFLET, Column(*PANELS[2], 404, 508))
    box.text("*The hearing clinic*", heading=None, above=0)
    for line in (
        "Level 2, West Wing",
        "Eastmere General Hospital",
        "Monday to Friday, 9 am to 4 pm",
        "Telephone 01632 960 154",
        "Text only: 07700 900 418",
    ):
        box.text(line)
    page.part = FOOT
    page.right(
        566,
        Face("Helvetica", 6.5, 8),
        810,
        "HA-214 | September 2025 | To be reviewed in 2027",
        role="furniture",
    )

    first = Run(page, 0, LEAFLET, Column(*PANELS[0], 40, 560))
    first.heading("Your first week", 1, face=LEAFLET_HEAD, above=0)
    first.text(
        "A hearing aid does not give you back the ears you had. It makes sounds louder and clearer, and your "
        "brain needs some weeks to sort them. Wear it for two hours on the first day, and a little longer on "
        "each day after that."
    )
    first.text(
        "Start at home, in a quiet room, with one person talking. Leave the supermarket and the pub for the "
        "second week. Your own voice will sound strange to you. That passes.",
        above=6,
    )
    first.heading("Putting it in", 1, face=LEAFLET_HEAD, above=14)
    first.items(
        (
            "Make sure that your hands are dry.",
            "Hold the mould by its thick edge, with the tube pointing up.",
            "Put the narrow end into the ear canal, and turn the mould backwards until it sits.",
            "Lift the aid over the top of your ear.",
            "Close the battery drawer. You will hear four short notes.",
        ),
        ("1", "2", "3", "4", "5"),
        18,
        above=5,
    )
    first.text("*If it hurts, take it out.* A mould that fits does not press.", above=8)
    first.text(
        "Take the aid out before you go to bed, before a shower, and before the hairdresser starts. Open the "
        "drawer when you put it away, so that the battery lasts longer.",
        above=6,
    )

    second = Run(page, 1, LEAFLET, Column(*PANELS[1], 40, 560))
    second.heading("Cleaning", 1, face=LEAFLET_HEAD, above=0)
    second.text(
        "Wipe the mould every evening with a dry cloth. Once a week, take it off the aid and wash it in warm "
        "water with a little soap. Blow through the tube, and let it dry overnight before you join the two "
        "parts again."
    )
    second.text(
        "The aid itself must never get wet. Do not use alcohol, wipes or a hair dryer on it.", above=6
    )
    second.heading("Changing the battery", 1, face=LEAFLET_HEAD, above=14)
    second.text(
        "A battery lasts about ten days. The aid plays two low notes when there is about an hour left."
    )
    second.items(
        (
            "Open the drawer with your fingernail.",
            "Take the old battery out, and pull the sticker off the new one.",
            "Wait one minute. The battery needs air to start.",
            "Put it in with the flat side up. The drawer closes without force.",
        ),
        ("1", "2", "3", "4"),
        18,
        above=5,
    )
    second.text(
        "New batteries are free. Collect them at the clinic, at any library in the county, or by post.",
        above=8,
    )
    second.text(
        "Keep batteries away from children and pets. *If one is swallowed, go to a hospital at once.*",
        above=6,
    )


# --- g5: a slide: wide screen, large letters ----------------------------------------------------------------


def slide(page: Page) -> None:
    """Two boxes of points side by side under a title. The box at the right is drawn first."""
    title, head = Face("Carlito Bold", 38, 44), Face("Carlito Bold", 24, 34)
    point, foot = Face("Carlito", 21, 27), Face("Carlito", 12, 15)
    page.inks[title] = page.inks[head] = "#1f3f77"
    page.inks[foot] = "#7a7a7a"
    right = Run(page, 2, point, Column(506, 892, 132, 440))
    right.heading("For managers", 2, face=head, above=0)
    right.items(
        (
            "Approve the hours of your team by noon on the 5th",
            "Name a deputy before you go on holiday",
            "The old spreadsheets are read-only from May",
        ),
        "•••",
        20,
        above=8,
    )
    page.part = FOOT
    page.put(
        516, foot, (68, "Payroll project"), (408, "Staff meeting, 4 March 2026"), (886, "7"), role="furniture"
    )
    page.part = 0
    page.put(84, title, (68, "What changes on 1 April"), heading=True, level=1)
    page.fill(68, 102, 892, 105, "#e0a030")
    left = Run(page, 1, point, Column(68, 454, 132, 440))
    left.heading("For everyone", 2, face=head, above=0)
    left.items(
        (
            "Payslips come by e-mail, on the 25th",
            "Overtime is paid in the month after you work it",
            "One form for a new address, a new name or a new bank",
        ),
        "•••",
        20,
        above=8,
    )
    page.part = 4
    page.put(474, point, (68, "Questions? Come to the payroll desk, room 1.14, any morning."))


# --- g6: the last page of an index: a small book, four narrow columns ---------------------------------------

INDEX = Face("Times", 8, 9.8)
ENTRIES = """
S
safety glasses, 10
saws, 30–32
screws
  blueing of, 48
  broken, removing, 74
  making new, 72
  slots of, 73
setting the hands, 148
shellac, 117
silvering a dial, 146–147
spring balance, 163
springs, 132–136
  cleaning of, 134
  hooks for, 135
  winder for, 133
steel, choosing, 43
striking
  count wheel, 124
  rack, 127
  wrong hour, 129
suspension spring, 161
T
tail stock, 62
tallow, 118
tapping a thread, 71–73
taps and dies, 70
teeth of a wheel
  counting, 94
  cutting, 97–103
  repairing one, 105
  shape of, 92
tempering, 44–47; _see also_ hardening
third wheel, 88, 131
throat of a saw, 31
timing machine, 159
tools
  borrowed, 12
  first ones to buy, 9–11
  for the lathe, 58–61
  sharpening of, 24–29
tower clocks, 201–208
  safety in the tower, 202
train, going, 85–91
train, striking, 122–130
tripoli powder, 116
turning
  between centres, 63
  brass, 64
  steel, 66
tweezers, 14
U
undercut pivots, 77
universal chuck, 59
unwinding by hand, 139
V
varnish, 119–120
  removing old, 113
vee block, 33
verge escapement, 167–171
vice, 15
  soft jaws for, 16
Vienna regulators, 187–190
  weights of, 189
W
wall brackets, 193
warning, 126, 128
washers, 81
water in the case, 111
wax, 118, 120
wear
  in holes, 79
  of pallets, 155
  of pivots, 76
weights
  casting in lead, 141
  hanging, 140
  lost, replacing, 142
wheel cutting, 97–103
winding
  by key, 137
  eight-day, 135
  square, worn, 138
wire, 34
wooden movements, 209–214
  bushing of, 211
workbench, 6–8
  height of, 7
  light above, 8
wrong hands on a dial, 149
Y
yearly care, 217
  list of jobs, 218
year clocks, 191
yoke, 133
Z
zinc, in brass, 36
zinc weights, 143
"""


def index_last(page: Page) -> None:
    """Four short columns under a running header. The pages that an entry names follow it."""
    small = Face("Times", 8.5, 11)
    page.part = HEAD
    page.ends(40, small, 40, 464, "226", "_Index_", role="furniture")
    page.rule(40, 464, 46, 0.4)
    wide, gap = 97, 12
    columns = [
        Column(40 + n * (wide + gap), 40 + n * (wide + gap) + wide, 58, 58 + 9.8 * 28) for n in range(4)
    ]
    text = Run(page, 0, INDEX, *columns)
    for entry in ENTRIES.strip().split("\n"):
        if len(entry) == 1:
            text.heading(f"*{entry}*", 0, face=Face("Times", 10, 12), heading=None, above=7)
        elif entry.startswith("  "):
            text.text(entry.strip(), margin=9, hang=9)
        else:
            text.text(entry, hang=18)


# --- g7: the data sheet of an instrument: A4, a dark band with white letters, two unequal columns -----------

SHEET, SHEET_HEAD = Face("Vera", 8, 12), Face("Vera Bold", 10, 14)
NAVY = "#16324f"


def data_sheet(page: Page) -> None:
    """Text beside a table of values without lines, and a ruled table over the whole width."""
    name, line = Face("Vera Bold", 23, 28), Face("Vera", 10.5, 14)
    page.inks[name] = page.inks[line] = "#ffffff"
    page.inks[SHEET_HEAD] = NAVY
    page.fill(0, 0, 595.3, 92, NAVY)
    page.put(50, name, (42, "Tidemark 40"), heading=True, level=1)
    page.put(71, line, (42, "Water level logger for wells, weirs and harbours"), heading=None)

    page.part = FOOT
    small = Face("Vera", 6.8, 9)
    page.ends(
        812,
        small,
        42,
        553,
        "Hollin Instruments, Marsh End, www.hollin.example",
        "DS-T40-EN rev. C",
        role="furniture",
    )
    page.rule(42, 553, 800, 0.4)

    page.fill(352, 110, 563, 446, "#e9eef4")
    values = Run(page, 3, SHEET, Column(362, 553, 120, 440))
    values.heading("Specifications", 2, face=SHEET_HEAD, above=0)
    values.skip(4)
    for label, value in (
        ("Range", "0 to 4, 10 or 40 m"),
        ("Accuracy", "0.05 % of the range"),
        ("Resolution", "1 mm"),
        ("Zero drift", "below 2 mm a year"),
        ("Temperature", "–5 to 50 °C"),
        ("Interval", "1 s to 24 h"),
        ("Memory", "1.2 million readings"),
        ("Battery", "3.6 V lithium, size C"),
        ("Battery life", "5 years at 1 h"),
        ("Length", "186 mm"),
        ("Diameter", "22 mm"),
        ("Weight", "310 g without cable"),
        ("Housing", "steel 1.4404, IP68"),
        ("Cable", "vented, 6 mm, black"),
        ("Interface", "RS-485, SDI-12"),
        ("Standard", "EN ISO 4373, class 1"),
    ):
        x0, _, top = values.place(18)
        page.row(top + 11, SHEET, [(x0, label), (x0 + 74, value)])

    text = Run(page, 1, SHEET, Column(42, 330, 116, 640))
    text.heading("Overview", 2, face=SHEET_HEAD, above=0)
    text.text(
        "The Tidemark 40 measures the depth of water and writes it to its own memory. It hangs on a cable in "
        "a well, a weir or a harbour basin, and needs no mast, no panel and no telephone line. One battery "
        "lasts five years at one reading an hour."
    )
    text.heading("Features", 2, face=SHEET_HEAD, above=12)
    text.items(
        (
            "Ceramic pressure cell that keeps its zero for years",
            "Vented cable, so that the weather does not move the reading",
            "Reads out by cable, or by telephone from up to 15 m away",
            "Fits into a one-inch pipe",
            "Two alarm levels, each with its own interval",
        ),
        "•••••",
        11,
        above=2,
    )
    text.heading("Installation", 2, face=SHEET_HEAD, above=12)
    text.text(
        "Fix the cable clamp to the edge of the well and lower the logger until it hangs a hand's breadth "
        "above the bottom. Write down the length of the cable. Start the logger with the program or with the "
        "magnet; a green light shows that it runs."
    )
    text.text(
        "*Do not drop the logger into the water.* A fall of two metres can crack the pressure cell, and the "
        "warranty does not cover it.",
        above=6,
    )
    text.heading("Service", 2, face=SHEET_HEAD, above=12)
    text.text(
        "Send the logger to us every five years. We change the battery and the seals, test the cell at eight "
        "depths, and send it back with a new certificate. This takes ten working days."
    )

    page.part = 5
    page.put(494, SHEET_HEAD, (42, "Ordering"), heading=True, level=2)
    page.fill(42, 502, 553, 520, NAVY)
    top_row = Face("Vera Bold", 8, 12.01)
    page.inks[top_row] = "#ffffff"
    at = (50, 190, 300, 420)
    page.row(514, top_row, list(zip(at, ("Order number", "Range", "Cable", "Weight, packed"), strict=True)))
    for n, row in enumerate(
        (
            ("T40-04-10", "0 to 4 m", "10 m", "1.1 kg"),
            ("T40-10-20", "0 to 10 m", "20 m", "1.6 kg"),
            ("T40-40-50", "0 to 40 m", "50 m", "3.2 kg"),
        ),
        start=1,
    ):
        page.row(514 + 18 * n, SHEET, list(zip(at, row, strict=True)))
        page.rule(42, 553, 520 + 18 * n, 0.4)
    after = Run(page, 6, SHEET, Column(42, 553, 584, 700))
    after.text(
        "Other lengths of cable on request, in steps of five metres. The clamp, the magnet and a printed "
        "certificate are in the box. The cable for the computer is sold separately (order number T40-USB)."
    )
    page.canvas.setLineWidth(0.8)
    for x0, top, x1, bottom in (
        (120, 672, 420, 700),
        (420, 676, 448, 696),
        (448, 682, 470, 690),
        (150, 672, 156, 700),
        (384, 672, 390, 700),
    ):
        page.canvas.rect(x0, page.height - bottom, x1 - x0, bottom - top)
    page.canvas.line(470, page.height - 686, 553, page.height - 686)
    page.canvas.setDash(3, 3)
    page.canvas.rect(90, page.height - 720, 463, 68)
    page.canvas.setDash()
    after = Run(page, 7, SHEET, Column(42, 553, 734, 780))
    after.text("The logger in a pipe of two inches (dashed). The cable leaves it on the right.")


# --- g8: a staff handbook: a small book, one column ---------------------------------------------------------

BOOK, BOOK_HEAD = Face("Caladea", 10, 13.6), Face("Caladea Bold", 11, 15)


def book_contents(page: Page) -> None:
    """The contents: chapters in bold and their sections, with dots up to the numbers of the pages."""
    page.part = 0
    page.put(84, Face("Caladea Bold", 20, 26), (54, "Contents"), heading=True, level=1)
    text = Run(page, 1, BOOK, Column(54, 378, 104, 590))
    for entry in (
        "1  Welcome to the bindery|1",
        "  1.1  Who we are and what we make|1",
        "  1.2  Your first day|2",
        "  1.3  People you should know|4",
        "2  Working hours and pay|6",
        "  2.1  Shifts|6",
        "  2.2  Overtime|8",
        "  2.3  When and how you are paid|9",
        "3  Safety|10",
        "  3.1  Guillotine, press and glue pots|10",
        "  3.2  First aid|13",
        "  3.3  If there is a fire|14",
        "4  Leave and absence|16",
        "  4.1  Annual leave|16",
        "  4.2  Notice|17",
        "  4.3  Sick leave|17",
        "  4.4  Family and care|19",
        "5  When things go wrong|21",
        "  5.1  Complaints|21",
        "  5.2  Warnings|22",
        "6  Leaving us|24",
        "Forms|26",
        "Index|31",
    ):
        name, number = entry.rsplit("|", 1)
        section = name.startswith("  ")
        text.skip(0 if section else 7)
        x0, x1, top = text.place(15)
        face = BOOK if section else Face("Caladea Bold", 10, 13.6)
        first, _, rest = name.strip().partition("  ")
        pieces = [(x0 + (18 if section else 0), first)] + (
            [(x0 + (44 if section else 18), rest)] if rest else []
        )
        end = pieces[-1][0] + width_of(words_of(pieces[-1][1]), face)
        at = x1 - width_of(words_of(number), face)
        dot = width_of(words_of("."), face)
        dots = "." * int((at - end - 9) / dot)
        page.put(top + 11, face, *pieces, (at - 4 - dot * len(dots), dots), (at, number))
    page.part = FOOT
    page.centre(622, Face("Caladea", 8.5, 11), 216, "iii", role="furniture")


def book_leave(page: Page) -> None:
    """Numbered headings, a table between two paragraphs, and points with letters."""
    small = Face("Caladea", 8.5, 11)
    page.part = HEAD
    page.ends(40, small, 54, 378, "_Leave and absence_", "17", role="furniture")
    text = Run(page, 1, BOOK, Column(54, 378, 60, 600))
    text.text(
        "a day off for every six hours that you worked on the holiday, to be taken before the end of the "
        "next month. Nobody has to work on two holidays that follow each other."
    )
    text.heading("4.2  Notice", 2, face=BOOK_HEAD, above=12)
    text.text(
        "Ask for leave as early as you can. The foreman says yes or no within three working days. How much "
        "notice we need depends on how long you want to be away, and on the season."
    )
    text.text("*Table 4.* Notice for annual leave", heading=None, above=8)
    page.rule(54, 378, text.y + 3, 0.8)
    for n, row in enumerate(
        (
            ("*Length of leave*", "*January to August*", "*September to December*"),
            ("One day", "2 working days", "1 week"),
            ("Two to five days", "2 weeks", "4 weeks"),
            ("More than five days", "6 weeks", "12 weeks"),
        )
    ):
        _, _, top = text.place(15)
        page.row(top + 14, BOOK._replace(size=9.2), list(zip((58, 164, 268), row, strict=True)))
        if n in (0, 3):
            page.rule(54, 378, top + 19, 0.4 if n == 0 else 0.8)
            text.y += 3 if n == 0 else 6
    text.text(
        "Autumn is our busiest time, because the schools and the calendar makers all want their books at "
        "once. Leave in October is given only in special cases.",
        above=6,
    )
    text.heading("4.3  Sick leave", 2, face=BOOK_HEAD, above=12)
    text.text("If you are ill, ring the bindery before your shift begins. Tell us:")
    text.items(
        (
            "that you are not coming, and, if you know it, for how long;",
            "whether something on your bench has to be finished that day;",
            "how we can reach you, if you are not at home.",
        ),
        ("(a)", "(b)", "(c)"),
        20,
        margin=10,
        above=2,
    )
    text.text(
        "From the fourth day we need a note from your doctor. Your wage is paid in full for the first six "
        "weeks. After that the sickness fund pays, and the office helps you with the form.",
        above=4,
    )
    text.text(
        "*Accidents at work are not sick leave.* Report them on the same day, however small, and write them "
        "in the red book by the door.",
        above=4,
    )
    text.text("People who are ill for more than a month are visited, if they want to be.", above=4)
    text.heading("4.4  Family and care", 2, face=BOOK_HEAD, above=12)
    text.text(
        "Parents may take ten days a year, without a doctor's note, to look after a child who is ill. The "
        "same holds for anyone who looks after a parent or a partner. The first five days are paid."
    )
    text.text(
        "If you need to leave in the middle of a shift because something has happened at home, tell the "
        "person at the next bench and go. The rest can be arranged later.",
        above=4,
    )


# --- g9: minutes of a meeting: A4, one column ---------------------------------------------------------------


def minutes(page: Page) -> None:
    """Names beside their labels, numbered headings, and who has to act, in bold at the right."""
    plain, head = Face("Carlito", 11, 14.4), Face("Carlito Bold", 11, 14.4)
    text = Run(page, 0, plain, Column(71, 524, 62, 770))
    text.text("Lower Weir Residents' Association", face=Face("Carlito Bold", 16, 21), heading=None)
    text.heading("Minutes of the committee meeting", 1, face=Face("Carlito Bold", 13, 18), above=0)
    text.text("Held in the reading room on Tuesday 4 November 2025, from 7.30 pm to 9.10 pm", above=2)
    for label, names in (
        (
            "Present:",
            "Oona Fairley (chair), Dev Patil (treasurer), Ruth Asher (secretary), Colm Brady, Hanne Lund, "
            "Joseph Tring",
        ),
        ("Apologies:", "Margaret Oyelaran"),
        ("Guest:", "Sergeant P. Whitlock, for item 4"),
    ):
        text.text(names, number=f"*{label}*", indent=72, hang=72, above=6)
    for head_, paragraphs, action in (
        (
            "1.  Minutes of the last meeting",
            (
                "The minutes of 7 October were read and signed. There was one correction: the bench by the "
                "weir was given by the sailing club and not by the parish.",
            ),
            "",
        ),
        (
            "2.  Matters arising",
            (
                "The county has replied about the footbridge. It will be painted in April. The committee "
                "thought this late but better than nothing.",
                "The key to the notice board has been found.",
            ),
            "Action: Ruth Asher to thank the county",
        ),
        (
            "3.  Treasurer's report",
            (
                "There are £1,862.40 in the account. The autumn fair brought in £418, which is £60 less than "
                "last year, because of the rain. Fourteen members have not paid for this year.",
            ),
            "Action: Dev Patil to write to them",
        ),
        (
            "4.  Cars on Mill Lane",
            (
                "Sergeant Whitlock said that eleven drivers were stopped on two mornings in October. Nine of "
                "them live on the lane. She advised against asking for a camera, which would take three "
                "years.",
                "Hanne Lund proposed a painted board made by the school. This was agreed by five votes to "
                "one.",
            ),
            "Action: Hanne Lund to speak to the head teacher",
        ),
        (
            "5.  Any other business",
            ("Colm Brady asked who feeds the swans. Nobody knew.",),
            "",
        ),
        (
            "6.  Next meeting",
            ("Tuesday 2 December 2025, 7.30 pm, in the reading room. Joseph Tring brings the biscuits.",),
            "",
        ),
    ):
        text.heading(head_, 2, face=head, above=10)
        for paragraph in paragraphs:
            text.text(paragraph, margin=18, above=2)
        if action:
            x0, x1, top = text.place(17)
            page.right(top + 13, head, x1, action)
    _, _, top = text.place(44)
    page.put(top + 40, plain, (71, "Signed (chair)"), (300, "Date"))
    page.rule(142, 280, top + 41, 0.5)
    page.rule(328, 460, top + 41, 0.5)
    page.part = FOOT
    small = Face("Carlito", 9, 12)
    page.ends(806, small, 71, 524, "Committee minutes, 4 November 2025", "Page 1 of 1", role="furniture")


# --- g10: a form of a town office: letter size --------------------------------------------------------------


def form(page: Page) -> None:
    """Fields on lines, some two to a row, under headings set in white on black bars."""
    plain, bar = Face("Helvetica", 9.4, 12.4), Face("Helvetica Bold", 10, 14)
    page.inks[bar] = "#ffffff"
    page.part = 0
    page.centre(
        54, Face("Helvetica", 10, 13), 306, "Town of Marsh End, Office of Streets and Parking", heading=None
    )
    page.centre(
        74,
        Face("Helvetica Bold", 15, 19),
        306,
        "Application to Close a Street for an Event",
        heading=True,
        level=1,
    )
    intro = Run(page, 1, plain, Column(50, 562, 86, 130))
    intro.text(
        "Send this form at least 45 days before the event. Print clearly or type. We cannot read an "
        "application that has blank fields; write “none” where a question does not concern you."
    )

    def part(y: float, name: str) -> None:
        page.fill(50, y - 11, 562, y + 4.5, "#000000")
        page.put(y, bar, (54, name), heading=True, level=2)

    def fields(y: float, *asked: tuple[float, str, float]) -> None:
        """One row of the form: each field with where it begins and where its line ends."""
        page.put(y, plain, *((x, label) for x, label, _ in asked))
        for x, label, end in asked:
            page.rule(x + width_of(words_of(label), plain) + 4, end, y + 1.5, 0.5)

    def boxes(y: float, label: str, at: float, choices: tuple[str, ...]) -> None:
        pieces, x = [(50, label)], at
        for choice in choices:
            page.canvas.setLineWidth(0.7)
            page.canvas.rect(x, page.height - y - 0.5, 7.5, 7.5)
            pieces.append((x + 12, choice))
            x += 12 + width_of(words_of(choice), plain) + 18
        page.put(y, plain, *pieces)

    page.part = 2
    part(142, "PART A.  WHO IS APPLYING")
    fields(166, (50, "1. Name of the organization", 562))
    fields(188, (50, "2. Contact person", 320), (332, "3. Telephone", 562))
    fields(210, (50, "4. Street address", 320), (332, "5. E-mail", 562))
    boxes(232, "6. Are you a", 118, ("Neighborhood group", "School or church", "Business", "Other"))
    part(262, "PART B.  THE EVENT")
    fields(286, (50, "7. Name of the event", 562))
    fields(308, (50, "8. Date", 200), (212, "9. Street closed from", 400), (412, "10. Open again at", 562))
    fields(330, (50, "11. Street to be closed", 562))
    fields(352, (50, "12. Between", 300), (312, "and", 562))
    boxes(374, "13. There will be", 142, ("Food", "Alcohol", "Amplified music", "Animals", "Tents or stages"))
    page.part = 3
    more = Run(page, 3, plain, Column(50, 562, 384, 440))
    more.text(
        "If you ticked “Food” or “Alcohol”, attach a copy of the license of each seller. Music must stop at "
        "10 p.m. on weekdays and at 11 p.m. on Fridays and Saturdays."
    )
    page.part = 5
    part(434, "PART C.  FEES")
    fees = Run(page, 6, plain, Column(50, 562, 446, 540))
    fees.text("Pay by check to the Town of Marsh End. Do not send cash. The fee is not returned if it rains.")
    fees.items(
        (
            "Block party of residents, no sales: $25",
            "Any other event of up to six hours: $140",
            "Each further hour, or part of an hour: $30",
        ),
        ("(a)", "(b)", "(c)"),
        18,
        above=3,
    )
    page.part = 8
    part(524, "PART D.  SIGNATURE")
    sign = Run(page, 9, plain, Column(50, 562, 536, 620))
    sign.text(
        "I am at least 21 years old. I will keep a lane 14 feet wide open for fire engines at all times, "
        "tell every household on the block in writing, and leave the street clean. I understand that the "
        "Town may end the event if one of these promises is broken."
    )
    page.part = 11
    page.rule(50, 330, 620, 0.5)
    page.rule(360, 562, 620, 0.5)
    page.put(631, Face("Helvetica", 7.5, 10), (50, "Signature of the contact person"), (360, "Date"))
    page.rule(50, 562, 660, 1)
    page.put(676, Face("Helvetica Bold", 9.4, 12.4), (50, "For office use only"), heading=None)
    fields(696, (50, "Received", 180), (192, "Fee paid", 320), (332, "Permit no.", 440), (452, "By", 562))
    page.part = FOOT
    tiny = Face("Helvetica", 7.5, 10)
    page.ends(756, tiny, 50, 562, "Form 27-C (rev. 6/2025)", "Page 1 of 1", role="furniture")


# --- g11: a business letter: A4 -----------------------------------------------------------------------------


def business_letter(page: Page) -> None:
    """A letterhead at the right, a line of references, and the particulars of the firm along the foot."""
    plain, small = Face("Vera", 9, 13.4), Face("Vera", 7.4, 10.6)
    firm = Face("Vera Bold", 15, 18)
    page.inks[firm] = "#8a1c1c"
    page.part = FOOT
    tiny = Face("Vera", 6.4, 8.6)
    page.rule(68, 527, 786, 0.4)
    page.centre(
        798,
        tiny,
        297.5,
        "Kessler Lifts Ltd. Registered office: 8 Dock Street, Marsh End. Company number 04120. Director: J. "
        "Kessler",
        role="furniture",
    )
    page.part = 0
    page.right(60, firm, 527, "Kessler Lifts", heading=None)
    for n, line in enumerate(
        ("8 Dock Street, Marsh End ME4 2TD", "Telephone 01632 960 207", "service@kessler.example")
    ):
        page.right(76 + 10.6 * n, small, 527, line)
    page.part = 1
    page.put(140, Face("Vera", 5.8, 8), (68, "Kessler Lifts, 8 Dock Street, Marsh End ME4 2TD"))
    page.rule(68, 230, 143, 0.3)
    for n, line in enumerate(("Weir House Management", "Mrs D. Achebe", "2 Weir House", "Eastmere EM1 7QA")):
        page.put(160 + 13.4 * n, plain, (68, line))
    page.part = 2
    page.put(
        238,
        small,
        (68, "Our reference: KL/25/118"),
        (228, "Your letter of: 3 November 2025"),
        (428, "18 November 2025"),
    )
    text = Run(page, 3, plain, Column(68, 527, 256, 770))
    text.text("*Yearly inspection of the passenger lift in Weir House*", heading=None, above=0)
    text.text("Dear Mrs Achebe,", above=13)
    text.text(
        "Thank you for your letter. Our engineer inspected the lift on 11 November. It is safe to use, and "
        "the certificate for the coming year is enclosed. He noted three things that should be done before "
        "the next inspection:",
        above=10,
    )
    text.items(
        (
            "The rubber edge of the door on the second floor is torn. The door still opens when it touches "
            "somebody, but more slowly than it should.",
            "The lamp in the shaft does not work. It is needed only by our own people, and we will replace "
            "it at our next visit without charge.",
            "The telephone in the car rings at the number of your former caretaker. Please tell us which "
            "number it should ring.",
        ),
        ("1.", "2.", "3."),
        20,
        above=5,
    )
    text.text(
        "We can replace the rubber edge for £186 and tax. The work takes about two hours, during which the "
        "lift cannot be used. If you agree, please sign the enclosed copy of this letter and send it back to "
        "us. We suggest a morning in the first week of December.",
        above=10,
    )
    text.text(
        "You also asked about the noise in the evening. It comes from the brake, not from the ropes, and is "
        "no cause for worry. The brake was made in 1987 and has never been quiet.",
        above=10,
    )
    text.text("*Please note our new telephone number above.*", above=10)
    text.text("Yours sincerely,", above=16)
    text.text("Magda Olsson", above=40)
    text.text("Head of inspections")
    text.text("Enclosures: certificate, copy of this letter", face=small, above=18)


# --- all of them --------------------------------------------------------------------------------------------

DOCUMENTS = {
    "g1.pdf": (LETTER, (("three columns, crossed", news_front), ("three columns over two", news_back))),
    "g2.pdf": (
        A4,
        (("two columns under a title", paper_first), ("two columns under a figure", paper_second)),
    ),
    "g3.pdf": (
        A4,
        (("headings in the margin", review_sideheads), ("two columns, table below", review_table)),
    ),
    "g4.pdf": (landscape(A4), (("three panels", leaflet_inside),)),
    "g5.pdf": ((960, 540), (("slide, two boxes", slide),)),
    "g6.pdf": ((504, 720), (("four columns, index", index_last),)),
    "g7.pdf": (A4, (("two unequal columns, tables", data_sheet),)),
    "g8.pdf": ((432, 648), (("one column, contents", book_contents), ("one column, table", book_leave))),
    "g9.pdf": (A4, (("one column, minutes", minutes),)),
    "g10.pdf": (LETTER, (("one column, form", form),)),
    "g11.pdf": (A4, (("one column, letter", business_letter),)),
}


def main(folder: str = str(HELDOUT)) -> None:
    register()
    rows = []
    for name, (size, pages) in DOCUMENTS.items():
        data, labelled = drawn(name, size, pages)
        (Path(folder) / name).write_bytes(data)
        rows += labelled
    labels.save(Path(folder), "generated", rows)
    print(f"{len(rows)} pages, {sum(len(row['lines']) for row in rows)} lines")


if __name__ == "__main__":
    main(*sys.argv[1:])
